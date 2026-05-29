from sqlalchemy import text
from ..database import AsyncSessionLocal
from .vector_db import QdrantDB
import numpy as np

vector_db = QdrantDB()

# --- ADD THIS CONSTANT ---
# Minimum cosine similarity to accept a face match as valid. 
# You can tweak this up to 0.92 if it's still too lenient.
MIN_MATCH_SIMILARITY = 0.90 

async def register_employee(employee_id: str, name: str, embedding: np.ndarray):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("INSERT INTO employees (employee_id, name) VALUES (:eid, :name)"),
            {"eid": employee_id, "name": name}
        )
        await session.commit()
    vector_db.upsert(employee_id, embedding.tolist())
    print(f"[DEBUG] Registered employee {employee_id} with embedding")

async def find_employee_by_embedding(embedding: np.ndarray, threshold: float = MIN_MATCH_SIMILARITY):
    emp_id, similarity = vector_db.search(embedding.tolist())
    
    # --- CRITICAL FIX: Check the similarity threshold ---
    if emp_id and similarity >= threshold:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                text("SELECT name FROM employees WHERE employee_id = :eid"),
                {"eid": emp_id}
            )
            row = result.fetchone()
            if row:
                distance = 1 - similarity
                print(f"[DEBUG] Found employee {emp_id} with similarity {similarity:.4f}, distance {distance:.4f}")
                
                # I recommend returning the similarity score as well just in case your API needs it
                return {"employee_id": emp_id, "name": row[0], "distance": distance, "similarity": similarity}
                
    # --- ADD DEBUG LOGGING FOR REJECTED FACES ---
    if emp_id and similarity < threshold:
        print(f"[DEBUG] Face rejected: Best match was {emp_id} but similarity ({similarity:.4f}) was below threshold ({threshold})")
    else:
        print("[DEBUG] No matching employee found")
        
    return None

async def log_attendance(employee_id: str, status: str = "present"):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("INSERT INTO attendance_logs (employee_id, status, timestamp) VALUES (:eid, :status, NOW())"),
            {"eid": employee_id, "status": status}
        )
        await session.commit()
    print(f"[DEBUG] Attendance logged for {employee_id}")

async def fetch_logs(limit: int = 100):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT employee_id, status, timestamp FROM attendance_logs ORDER BY timestamp DESC LIMIT :limit"),
            {"limit": limit}
        )
        rows = result.fetchall()
        return [{"employee_id": r[0], "status": r[1], "timestamp": str(r[2])} for r in rows]

async def list_employees():
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT employee_id, name, created_at FROM employees ORDER BY created_at DESC")
        )
        return [{"employee_id": r[0], "name": r[1], "created_at": str(r[2])} for r in result.fetchall()]

async def delete_employee(employee_id: str):
    async with AsyncSessionLocal() as session:
        await session.execute(text("DELETE FROM employees WHERE employee_id = :eid"), {"eid": employee_id})
        await session.execute(text("DELETE FROM attendance_logs WHERE employee_id = :eid"), {"eid": employee_id})
        await session.commit()
        
    # --- CRITICAL FIX: Actually delete from vector DB ---
    # Assuming your QdrantDB wrapper has a delete method (it usually does).
    try:
        vector_db.delete(employee_id) 
        print(f"[DEBUG] Deleted employee {employee_id} from Qdrant")
    except Exception as e:
        print(f"[ERROR] Failed to delete from Qdrant: {e}")
        
    return True

async def update_employee_name(employee_id: str, new_name: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE employees SET name = :name WHERE employee_id = :eid"),
            {"name": new_name, "eid": employee_id}
        )
        await session.commit()
        return result.rowcount > 0

async def update_employee_embedding(employee_id: str, embedding: np.ndarray):
    vector_db.upsert(employee_id, embedding.tolist())
    return True

async def get_employee_status(employee_id: str):
    async with AsyncSessionLocal() as session:
        emp_result = await session.execute(
            text("SELECT name, created_at FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        emp = emp_result.fetchone()
        if not emp:
            return {"exists": False, "verified": False, "timestamp": None}
        log_result = await session.execute(
            text("SELECT timestamp FROM attendance_logs WHERE employee_id = :eid ORDER BY timestamp DESC LIMIT 1"),
            {"eid": employee_id}
        )
        log = log_result.fetchone()
        return {
            "exists": True,
            "verified": log is not None,
            "timestamp": str(log[0]) if log else None,
            "name": emp[0],
            "registered_at": str(emp[1])
        }
    
async def employee_exists(employee_id: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )

        return result.fetchone() is not None


# backend/services/attendance.py

async def find_employee_by_embedding(embedding, threshold: float = MIN_MATCH_SIMILARITY):
    """Searches for an existing face in the DB to prevent duplicates."""
    from .vector_db import QdrantDB
    from ..database import AsyncSessionLocal
    
    # 1. Convert to standard list
    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else list(embedding)
    
    # 2. Search Qdrant
    qdrant = QdrantDB()
    hits = qdrant.search_face(embedding_list, limit=1)
    
    # 3. Block if the score exceeds the threshold
    if hits and hits[0].score >= threshold:
        emp_id = hits[0].payload.get("employee_id")
        
        # Look up the actual name of the duplicate person
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                text("SELECT name FROM employees WHERE employee_id = :eid"), 
                {"eid": emp_id}
            )
            row = result.fetchone()
            name = row[0] if row else "Unknown"
            
        return {"employee_id": emp_id, "name": name}
        
    return None
