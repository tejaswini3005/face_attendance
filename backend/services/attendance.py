from sqlalchemy import text
from ..database import AsyncSessionLocal
from .vector_db import QdrantDB
from ..config import settings
import numpy as np

vector_db = QdrantDB()

# Standard target threshold constraint for strict verification matches
MIN_MATCH_SIMILARITY = settings.MATCH_THRESHOLD if settings.MATCH_THRESHOLD > 0 else 0.78

async def register_employee(employee_id: str, name: str, embedding: np.ndarray | list):
    # 1. Safely convert to a standard list regardless of input type
    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else list(embedding)

    async with AsyncSessionLocal() as session:
        try:
            # Insert into Postgres
            await session.execute(
                text("INSERT INTO employees (employee_id, name) VALUES (:eid, :name)"),
                {"eid": employee_id, "name": name}
            )
            
            # 2. Upsert into Qdrant BEFORE committing the SQL session
            vector_db.upsert(employee_id, embedding_list)
            
            # Commit only if both operations succeed
            await session.commit()
            print(f"[DEBUG] Registered employee {employee_id} with embedding")
            
        except Exception as e:
            # Roll back the relational DB insert if Qdrant or anything else fails
            await session.rollback()
            print(f"[ERROR] Failed to register employee {employee_id}: {e}")
            raise e

async def verify_employee_face(employee_id: str, current_embedding: np.ndarray, threshold: float = MIN_MATCH_SIMILARITY):
    """
    Performs 1:1 verification checking the specified employee profile.
    Saves massive overhead computing data comparisons on low-spec hardware.
    """
    # Step 1: Early Exit Check - Query relational DB first to ensure employee exists
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT name FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        row = result.fetchone()
        if not row:
            print(f"[DEBUG] Verification rejected: Employee ID '{employee_id}' does not exist in Database.")
            return None
        
        employee_name = row[0]

    # Step 2: Fetch corresponding embedding from Qdrant
    stored_vector = vector_db.get_vector_by_id(employee_id)
    if stored_vector is None:
        print(f"[DEBUG] Verification rejected: No vector embedding registered for Employee ID '{employee_id}'.")
        return None

    # Convert lists to numpy structures safely for matrix operations
    stored_vector = np.array(stored_vector, dtype=np.float32)
    current_embedding = np.array(current_embedding, dtype=np.float32).flatten()

    # Step 3: Compute localized Cosine Similarity (Dot Product on L2 Normalized Vectors)
    similarity = float(np.dot(current_embedding, stored_vector))
    distance = 1.0 - similarity

    print(f"[DEBUG] 1:1 Verification score calculated for {employee_id} ({employee_name}): Similarity={similarity:.4f}")

    # Step 4: Evaluate compliance thresholds
    if similarity >= threshold:
        print(f"[DEBUG] Face Verified! Match score {similarity:.4f} satisfies threshold limit requirement.")
        return {
            "employee_id": employee_id,
            "name": employee_name,
            "distance": distance,
            "similarity": similarity,
            "verified": True
        }
    else:
        print(f"[DEBUG] Face Rejected: Match score {similarity:.4f} falls below required threshold ({threshold:.2f}).")
        return {
            "employee_id": employee_id,
            "name": employee_name,
            "distance": distance,
            "similarity": similarity,
            "verified": False
        }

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

async def find_employee_by_embedding(embedding):
    """Searches for an existing face in the DB to prevent duplicates."""
    from .vector_db import QdrantDB
    from ..config import settings
    
    # Convert numpy array to flat list for Qdrant
    if hasattr(embedding, 'tolist'):
        embedding = embedding.tolist()
        
    qdrant = QdrantDB()
    hits = qdrant.search_face(embedding, limit=1)
    
    # Use the same configured match threshold as verification.
    threshold = settings.MATCH_THRESHOLD
    
    if hits and hits[0].score >= threshold:
        emp_id = hits[0].payload.get("employee_id", "Unknown ID")
        # We return a dict to satisfy the employees.py route requirements
        return {"employee_id": emp_id, "name": "Already Registered User"}
        
    return None