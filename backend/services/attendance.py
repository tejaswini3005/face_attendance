# services/attendance.py

from sqlalchemy import text
from ..database import AsyncSessionLocal
from .vector_db import vector_db        
from ..config import settings
import numpy as np
from typing import Optional

# ── Threshold ─────────────────────────────────────────────────────────────
MIN_MATCH_SIMILARITY = settings.MATCH_THRESHOLD if settings.MATCH_THRESHOLD > 0 else 0.78


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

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
            vector_db.upsert(employee_id, name, embedding_list)
            
            # Commit only if both operations succeed
            await session.commit()
            print(f"[DEBUG] Registered employee {employee_id} with embedding")
            
        except Exception as e:
            # Roll back the relational DB insert if Qdrant or anything else fails
            await session.rollback()
            print(f"[ERROR] Failed to register employee {employee_id}: {e}")
            raise e

async def verify_employee_face(
    employee_id: str,
    current_embedding: np.ndarray,
    threshold: float = MIN_MATCH_SIMILARITY
):
    """
    1:1 check: does this face match the stored embedding for this specific employee?

    Returns dict with verified=True/False, or None if employee doesn't exist.
    """
    # Step 1: Confirm employee exists in SQL
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT name FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        row = result.fetchone()

    if not row:
        print(f"[VERIFY] Rejected: employee_id '{employee_id}' not in database")
        return None

    employee_name = row[0]

    # Step 2: Fetch stored embedding from Qdrant
    stored_vector = vector_db.get_vector_by_employee_id(employee_id)   
    if stored_vector is None:
        print(f"[VERIFY] Rejected: no embedding found in Qdrant for '{employee_id}'")
        return None

    # Step 3: Cosine similarity (both vectors should already be L2-normalized)
    stored  = np.array(stored_vector,    dtype=np.float32).flatten()
    current = np.array(current_embedding, dtype=np.float32).flatten()

    # Re-normalize just in case
    stored  = stored  / (np.linalg.norm(stored)  + 1e-8)
    current = current / (np.linalg.norm(current) + 1e-8)

    similarity = float(np.dot(current, stored))
    distance   = 1.0 - similarity

    print(f"[VERIFY] {employee_id} ({employee_name}): "
          f"similarity={similarity:.4f} threshold={threshold:.2f}")

    return {
        "employee_id": employee_id,
        "name":        employee_name,
        "similarity":  similarity,
        "distance":    distance,
        "verified":    similarity >= threshold,
    }


# ---------------------------------------------------------------------------
# Attendance logging
# ---------------------------------------------------------------------------

async def log_attendance(employee_id: str, status: str = "present"):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO attendance_logs (employee_id, status, timestamp)
                VALUES (:eid, :status, NOW())
            """),
            {"eid": employee_id, "status": status}
        )
        await session.commit()
    print(f"[ATTENDANCE] Logged '{status}' for {employee_id}")


async def fetch_logs(limit: int = 100):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                SELECT a.employee_id, e.name, a.status, a.timestamp
                FROM attendance_logs a
                LEFT JOIN employees e ON e.employee_id = a.employee_id
                ORDER BY a.timestamp DESC
                LIMIT :limit
            """),
            {"limit": limit}
        )
        rows = result.fetchall()
    return [
        {
            "employee_id": r[0],
            "name":        r[1] or "Unknown",
            "status":      r[2],
            "timestamp":   str(r[3]),
        }
        for r in rows
    ]


async def fetch_logs_for_employee(employee_id: str):
    """
    Required by attendance.py route: GET /logs/{employee_id}
    Returns None if the employee doesn't exist at all.
    """
    async with AsyncSessionLocal() as session:
        # Check employee exists first
        check = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        if not check.fetchone():
            return None

        result = await session.execute(
            text("""
                SELECT status, timestamp
                FROM attendance_logs
                WHERE employee_id = :eid
                ORDER BY timestamp DESC
            """),
            {"eid": employee_id}
        )
        rows = result.fetchall()

    return [
        {"status": r[0], "timestamp": str(r[1])}
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Employee management
# ---------------------------------------------------------------------------

async def list_employees():
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT employee_id, name, created_at FROM employees ORDER BY created_at DESC")
        )
        return [
            {"employee_id": r[0], "name": r[1], "created_at": str(r[2])}
            for r in result.fetchall()
        ]


async def delete_employee(employee_id: str):
    """Delete from SQL (employees + logs) and remove embedding from Qdrant."""
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("DELETE FROM attendance_logs WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.execute(
            text("DELETE FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.commit()

    try:
        vector_db.delete(employee_id)
    except Exception as e:
        print(f"[ATTENDANCE][ERROR] Qdrant delete failed for {employee_id}: {e}")

    return True


async def update_employee_name(employee_id: str, new_name: str) -> bool:
    """
    Update name in SQL and re-upsert the Qdrant payload so search()
    always returns the current name.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE employees SET name = :name WHERE employee_id = :eid"),
            {"name": new_name, "eid": employee_id}
        )
        await session.commit()
        updated = result.rowcount > 0

    if updated:
        # Re-upsert Qdrant with new name but same existing vector
        stored_vector = vector_db.get_vector_by_employee_id(employee_id)
        if stored_vector is not None:
            vector_db.upsert(employee_id, new_name, stored_vector)
            print(f"[ATTENDANCE] Qdrant payload updated: {employee_id} → '{new_name}'")
        else:
            print(f"[ATTENDANCE][WARN] No Qdrant vector to re-upsert for {employee_id}")

    return updated


async def update_employee_embedding(employee_id: str, name: str, embedding: np.ndarray):
    """
    Replace the stored face embedding (e.g. after face update).
    Requires name so Qdrant payload stays consistent.
    """
    vector_db.upsert(employee_id, name, embedding.tolist())
    print(f"[ATTENDANCE] Embedding updated for {employee_id} ({name})")
    return True


async def get_employee_status(employee_id: str):
    async with AsyncSessionLocal() as session:
        emp = await session.execute(
            text("SELECT name, created_at FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        emp_row = emp.fetchone()
        if not emp_row:
            return {"exists": False, "verified": False, "timestamp": None}

        log = await session.execute(
            text("""
                SELECT timestamp FROM attendance_logs
                WHERE employee_id = :eid
                ORDER BY timestamp DESC LIMIT 1
            """),
            {"eid": employee_id}
        )
        log_row = log.fetchone()

    return {
        "exists":        True,
        "name":          emp_row[0],
        "registered_at": str(emp_row[1]),
        "verified":      log_row is not None,
        "timestamp":     str(log_row[0]) if log_row else None,
    }


async def employee_exists(employee_id: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        return result.fetchone() is not None


async def find_employee_by_embedding(embedding) -> Optional[dict]:
    """
    Check if a face is already registered (used during registration
    to prevent duplicate entries).
    Uses the singleton vector_db, not a new QdrantDB() instance.
    """
    if hasattr(embedding, 'tolist'):
        embedding = embedding.tolist()

    # Reuse search() with the configured threshold
    result = await vector_db.search(embedding, threshold=settings.MATCH_THRESHOLD)

    if result:
        print(f"[ATTENDANCE] Duplicate face detected: {result['employee_id']} ({result['name']})")
        return {
            "employee_id": result["employee_id"],
            "name":        result["name"],
        }

    return None