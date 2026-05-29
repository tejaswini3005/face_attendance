from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from ..config import settings
import uuid
import os

# --- CRITICAL: GLOBAL CLIENT INITIALIZATION ---
# This happens once when the server starts. 
# All instances of QdrantDB will now share this single connection.
_global_client = QdrantClient(path="./qdrant_data")

class QdrantDB:
    def __init__(self):
        # Use the shared global client instead of creating a new one
        self.client = _global_client
        self.collection = settings.QDRANT_COLLECTION
        self._ensure_collection()

    def _ensure_collection(self):
        """Ensures the collection exists without creating redundant connections."""
        try:
            collections = [
                c.name for c in self.client.get_collections().collections
            ]
            if self.collection not in collections:
                print(f"[DEBUG] Creating collection: {self.collection}")
                self.client.create_collection(
                    collection_name=self.collection,
                    vectors_config=VectorParams(
                        size=settings.VECTOR_SIZE,
                        distance=Distance.COSINE
                    )
                )
        except Exception as e:
            print(f"[ERROR] Failed to check/create collection: {e}")

    def upsert(self, employee_id: str, embedding: list):
        # We use uuid5 to ensure the same employee_id always generates the same point_id
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, employee_id))
        point = PointStruct(
            id=point_id,
            vector=embedding,
            payload={"employee_id": employee_id}
        )
        self.client.upsert(
            collection_name=self.collection,
            points=[point]
        )
        print(f"[DEBUG] DB: Saved vector for employee {employee_id}")

    def get_vector_by_id(self, employee_id: str):
        """Fetches the exact face vector for 1:1 comparison."""
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, employee_id))
        try:
            points = self.client.retrieve(
                collection_name=self.collection,
                ids=[point_id],
                with_vectors=True
            )
            if points:
                return points[0].vector
        except Exception as e:
            print(f"[ERROR] DB: Retrieval failed for {employee_id}: {e}")
        return None

    def delete(self, employee_id: str):
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, employee_id))
        try:
            self.client.delete(
                collection_name=self.collection,
                points_selector=[point_id]
            )
            print(f"[DEBUG] DB: Deleted vector for {employee_id}")
        except Exception as e:
            print(f"[ERROR] DB: Delete failed: {e}")

    def search_face(self, embedding: list, limit: int = 1):
        """Searches Qdrant using the collection name explicitly."""
        try:
            # Explicitly calling search on the collection
            return self.client.search(
                collection_name=self.collection,
                query_vector=embedding,
                limit=limit,
                with_payload=True
            )
        except Exception as e:
            # If 'search' still fails, try the newer 'query_points' method
            try:
                print("[DEBUG] 'search' failed, trying 'query_points'...")
                return self.client.query_points(
                    collection_name=self.collection,
                    query=embedding,
                    limit=limit
                ).points
            except Exception as e2:
                print(f"[ERROR] Both search methods failed: {e2}")
                return []

    def clear_all(self):
        """Purges the database. Use with caution."""
        try:
            print(f"[DEBUG] DB: Resetting collection {self.collection}")
            self.client.delete_collection(collection_name=self.collection)
            self._ensure_collection()
            print("[DEBUG] DB: Collection successfully reset.")
        except Exception as e:
            print(f"[ERROR] DB: Clear failed: {e}")