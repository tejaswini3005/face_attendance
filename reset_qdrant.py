# reset_qdrant.py
import sys
import os
sys.path.append(os.getcwd())

from backend.services.vector_db import QdrantDB

def wipe_vectors():
    try:
        qdb = QdrantDB()
        qdb.clear_all()
        print("✅ Qdrant Vector Database has been fully reset to match Postgres!")
    except Exception as e:
        print(f"❌ Failed to clear Qdrant: {e}")

if __name__ == "__main__":
    wipe_vectors()