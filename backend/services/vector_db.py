from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from ..config import settings
import uuid

class QdrantDB:
    def __init__(self):
        self.client = QdrantClient(path="./qdrant_data")
        self.collection = settings.QDRANT_COLLECTION
        self._ensure_collection()

    def _ensure_collection(self):
        collections = [
            c.name for c in self.client.get_collections().collections
        ]

        if self.collection not in collections:
            self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(
                    size=settings.VECTOR_SIZE,
                    distance=Distance.COSINE
                )
            )

    def upsert(self, employee_id: str, embedding: list):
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
        
    def search(self, embedding: list, limit=3): # Changed limit to 3
        try:
            results = self.client.query_points(
                collection_name=self.collection,
                query=embedding,
                limit=limit
            ).points

            if results:
                # Look through the top 3 matches
                for match in results:
                    print(f"[DEBUG] Checking match {match.payload['employee_id']} - score: {match.score:.4f}")
                    if match.score >= settings.MATCH_THRESHOLD:
                        # We found a valid match!
                        return match.payload["employee_id"], match.score

                # If no match crosses the 0.90 threshold, return the top one so the logs show what it was closest to
                return results[0].payload["employee_id"], results[0].score

        except Exception as e:
            print(f"[ERROR] Qdrant search failed: {e}")

        return None, None

    # --- ADD THIS NEW METHOD ---
    def delete(self, employee_id: str):
        # We must regenerate the exact same UUID used in the upsert method
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, employee_id))
        
        try:
            self.client.delete(
                collection_name=self.collection,
                points_selector=[point_id]
            )
            print(f"[DEBUG] Successfully deleted vector for {employee_id}")
        except Exception as e:
            print(f"[ERROR] Qdrant delete failed: {e}")


    def clear_all(self):
        """Completely purges all vector embeddings from the collection."""
        try:
            print(f"[DEBUG] Dropping Qdrant collection: {self.collection}")
            self.client.delete_collection(collection_name=self.collection)
            # Recreate it empty immediately using your existing check
            self._ensure_collection()
            print("[DEBUG] Qdrant collection successfully reset and ready.")
        except Exception as e:
            print(f"[ERROR] Failed to clear Qdrant collection: {e}")