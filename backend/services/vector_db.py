# services/vector_db.py

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue
from ..config import settings
import uuid
import numpy as np
from typing import Optional, Dict, List

# ── Single shared connection (created once at startup) ────────────────────
_global_client = QdrantClient(path="./qdrant_data")


class QdrantDB:
    def __init__(self):
        self.client = _global_client
        self.collection = settings.QDRANT_COLLECTION
        self._ensure_collection()

    # ── Internal ──────────────────────────────────────────────────────────

    def _ensure_collection(self):
        """Create collection if it doesn't exist yet."""
        try:
            existing = [c.name for c in self.client.get_collections().collections]
            if self.collection not in existing:
                print(f"[QDRANT] Creating collection: {self.collection}")
                self.client.create_collection(
                    collection_name=self.collection,
                    vectors_config=VectorParams(
                        size=settings.VECTOR_SIZE,
                        distance=Distance.COSINE
                    )
                )
                print(f"[QDRANT] Collection '{self.collection}' created.")
        except Exception as e:
            print(f"[QDRANT][ERROR] _ensure_collection failed: {e}")

    def _make_point_id(self, employee_id: str) -> str:
        """Deterministic UUID from employee_id so upsert is idempotent."""
        return str(uuid.uuid5(uuid.NAMESPACE_DNS, employee_id))

    def _normalize(self, embedding) -> list:
        """L2-normalize before storing/searching for consistent cosine scores."""
        arr = np.array(embedding, dtype=np.float32)
        norm = np.linalg.norm(arr)
        if norm > 1e-8:
            arr = arr / norm
        return arr.tolist()

    # ── Write ─────────────────────────────────────────────────────────────

    def upsert(self, employee_id: str, name: str, embeddings: list):
        """
        Store or update one or more face embeddings for an employee.
        Allows multiple vectors per employee for robust matching in different angles/lightings.
        Stores the primary/averaged vector at the standard deterministic ID for backward compatibility,
        and individual templates at sequential sub-IDs.
        """
        # First, delete existing points for this employee to keep index clean
        self.delete(employee_id)

        # Convert to list of embeddings if single embedding is passed
        if len(embeddings) == 0:
            return

        # Check if it is a list of lists/ndarrays or just a single list of floats
        if not isinstance(embeddings[0], (list, np.ndarray)):
            embeddings_list = [embeddings]
        else:
            embeddings_list = embeddings

        points = []
        for idx, emb in enumerate(embeddings_list):
            # idx == 0 is the primary vector (usually the average of all snaps)
            # Store primary at the standard deterministic employee UUID
            if idx == 0:
                point_id = self._make_point_id(employee_id)
            else:
                point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{employee_id}_{idx}"))
                
            point = PointStruct(
                id=point_id,
                vector=self._normalize(emb),
                payload={
                    "employee_id": employee_id,
                    "name": name,
                }
            )
            points.append(point)

        try:
            self.client.upsert(
                collection_name=self.collection,
                points=points
            )
            print(f"[QDRANT] Upserted {len(points)} vector(s) for {employee_id} ({name})")
        except Exception as e:
            print(f"[QDRANT][ERROR] upsert failed for {employee_id}: {e}")
            raise

    def delete(self, employee_id: str):
        """Remove all stored embeddings by employee_id."""
        point_id = self._make_point_id(employee_id)
        try:
            # Delete by payload filter to wipe all multi-template points
            self.client.delete(
                collection_name=self.collection,
                points_selector=Filter(
                    must=[
                        FieldCondition(
                            key="employee_id",
                            match=MatchValue(value=employee_id)
                        )
                    ]
                )
            )
            # Fallback direct delete for old single-point records just in case
            self.client.delete(
                collection_name=self.collection,
                points_selector=[point_id]
            )
            print(f"[QDRANT] Deleted all vectors for {employee_id}")
        except Exception as e:
            print(f"[QDRANT][ERROR] delete failed for {employee_id}: {e}")

    def clear_all(self):
        """Wipe and recreate the collection. Use with caution."""
        try:
            print(f"[QDRANT] Resetting collection: {self.collection}")
            self.client.delete_collection(collection_name=self.collection)
            self._ensure_collection()
            print("[QDRANT] Collection reset complete.")
        except Exception as e:
            print(f"[QDRANT][ERROR] clear_all failed: {e}")

    # ── Read ──────────────────────────────────────────────────────────────

    def get_vector_by_employee_id(self, employee_id: str) -> Optional[list]:
        """
        Fetch the stored embedding for a specific employee.
        Used by Mode 1 (1:1 verify) in attendance.py via verify_employee_face().
        """
        point_id = self._make_point_id(employee_id)
        try:
            points = self.client.retrieve(
                collection_name=self.collection,
                ids=[point_id],
                with_vectors=True
            )
            if points:
                print(f"[QDRANT] Retrieved vector for {employee_id}")
                return points[0].vector
            print(f"[QDRANT] No vector found for {employee_id}")
            return None
        except Exception as e:
            print(f"[QDRANT][ERROR] get_vector_by_employee_id failed for {employee_id}: {e}")
            return None

    def get_all_vectors_by_employee_id(self, employee_id: str) -> List[list]:
        """Retrieve all stored vector templates for an employee."""
        try:
            results = self.client.scroll(
                collection_name=self.collection,
                scroll_filter=Filter(
                    must=[
                        FieldCondition(
                            key="employee_id",
                            match=MatchValue(value=employee_id)
                        )
                    ]
                ),
                limit=10,
                with_vectors=True
            )
            points = results[0]
            if points:
                print(f"[QDRANT] Retrieved {len(points)} vector templates for {employee_id}")
                return [p.vector for p in points if p.vector is not None]
            print(f"[QDRANT] No vector templates found for {employee_id}")
            return []
        except Exception as e:
            print(f"[QDRANT][ERROR] get_all_vectors_by_employee_id failed for {employee_id}: {e}")
            return []

    async def search(self, embedding: list, threshold: Optional[float] = None) -> Optional[Dict]:
        """
        Mode 2 — Auto Search.
        Searches all stored embeddings and returns the best match
        only if its similarity score is >= threshold.

        Returns:
            {
                "employee_id": str,
                "name": str,
                "score": float   ← cosine similarity (0.0 – 1.0)
            }
            or None if no match above threshold.
        """
        if threshold is None:
            threshold = settings.MATCH_THRESHOLD

        normalized = self._normalize(embedding)

        try:
            # Try standard search first
            results = self.client.search(
                collection_name=self.collection,
                query_vector=normalized,
                limit=1,
                with_payload=True
            )
        except Exception as e:
            print(f"[QDRANT] search() failed ({e}), trying query_points()...")
            try:
                results = self.client.query_points(
                    collection_name=self.collection,
                    query=normalized,
                    limit=1
                ).points
            except Exception as e2:
                print(f"[QDRANT][ERROR] Both search methods failed: {e2}")
                return None

        if not results:
            print("[QDRANT] search: no results returned")
            return None

        best = results[0]

        # Qdrant COSINE distance returns score in [0, 1] where 1 = identical
        score = float(best.score)
        payload = best.payload or {}

        employee_id = payload.get("employee_id", "")
        name = payload.get("name", "Unknown")  # falls back if old records lack name

        print(f"[QDRANT] Best match: {employee_id} ({name}) score={score:.4f} threshold={threshold}")

        if score < threshold:
            print(f"[QDRANT] Score {score:.4f} below threshold {threshold} — rejected")
            return None

        return {
            "employee_id": employee_id,
            "name":        name,
            "score":       score,
        }


# ── Singleton used across the app ─────────────────────────────────────────
vector_db = QdrantDB()