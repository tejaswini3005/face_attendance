from sqlalchemy import text
from ..database import AsyncSessionLocal
from .vector_db import vector_db
from ..config import settings
import numpy as np
from typing import Optional

MIN_MATCH_SIMILARITY = settings.MATCH_THRESHOLD if settings.MATCH_THRESHOLD > 0 else 0.72


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

async def register_employee(employee_id: str, name: str, embedding, dealer_id: str = None):
    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else list(embedding)

    async with AsyncSessionLocal() as session:
        try:
            await session.execute(
                text("""
                    INSERT INTO employees (employee_id, name, dealer_id, has_face_registered)
                    VALUES (:eid, :name, :did, true)
                """),
                {"eid": employee_id, "name": name, "did": dealer_id}
            )
            vector_db.upsert(employee_id, name, embedding_list)
            await session.commit()
            print(f"[DEBUG] Registered employee {employee_id}")
        except Exception as e:
            await session.rollback()
            print(f"[ERROR] Failed to register employee {employee_id}: {e}")
            raise


# ---------------------------------------------------------------------------
# Face verification / identification
# ---------------------------------------------------------------------------

async def verify_employee_face(employee_id: str, current_embedding: np.ndarray, threshold: float = MIN_MATCH_SIMILARITY):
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
    stored_vector = vector_db.get_vector_by_employee_id(employee_id)
    if stored_vector is None:
        print(f"[VERIFY] Rejected: no embedding found in Qdrant for '{employee_id}'")
        return None

    stored  = np.array(stored_vector,     dtype=np.float32).flatten()
    current = np.array(current_embedding, dtype=np.float32).flatten()
    stored  = stored  / (np.linalg.norm(stored)  + 1e-8)
    current = current / (np.linalg.norm(current) + 1e-8)

    similarity = float(np.dot(current, stored))
    distance   = 1.0 - similarity

    print(f"[VERIFY] {employee_id} ({employee_name}): similarity={similarity:.4f} threshold={threshold:.2f}")

    return {
        "employee_id": employee_id,
        "name":        employee_name,
        "similarity":  similarity,
        "distance":    distance,
        "verified":    similarity >= threshold,
    }


async def identify_employee_face(current_embedding: np.ndarray, threshold: float = MIN_MATCH_SIMILARITY):
    embedding_list = current_embedding.tolist() if hasattr(current_embedding, 'tolist') else list(current_embedding)
    result = await vector_db.search(embedding_list, threshold=threshold)

    if not result:
        print(f"[IDENTIFY] No match found above threshold={threshold:.2f}")
        return {"verified": False}

    print(f"[IDENTIFY] Matched {result['employee_id']} ({result['name']}) similarity={result.get('score', '?'):.4f}")
    return {
        "verified":    True,
        "employee_id": result["employee_id"],
        "name":        result["name"],
        "similarity":  result.get("score", 0.0),
        "distance":    1.0 - result.get("score", 0.0),
    }


async def find_employee_by_embedding(embedding) -> Optional[dict]:
    if hasattr(embedding, 'tolist'):
        embedding = embedding.tolist()
    result = await vector_db.search(embedding, threshold=settings.MATCH_THRESHOLD)
    if result:
        return {"employee_id": result["employee_id"], "name": result["name"]}
    return None


# ---------------------------------------------------------------------------
# Attendance logging
# ---------------------------------------------------------------------------

async def log_attendance(employee_id: str, status: str = "present"):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("INSERT INTO attendance_logs (employee_id, status, timestamp) VALUES (:eid, :status, NOW())"),
            {"eid": employee_id, "status": status}
        )
        await session.commit()
    print(f"[ATTENDANCE] Logged '{status}' for {employee_id}")


async def create_manual_log(employee_id: str, status: str):
    async with AsyncSessionLocal() as session:
        check = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        if not check.fetchone():
            raise ValueError(f"Employee {employee_id} does not exist")
        await session.execute(
            text("INSERT INTO attendance_logs (employee_id, status, timestamp) VALUES (:eid, :status, NOW())"),
            {"eid": employee_id, "status": status}
        )
        await session.commit()
    return {"message": f"Manual log created for {employee_id}"}


async def update_log_status(log_id: str, status: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE attendance_logs SET status = :status WHERE id = :lid"),
            {"status": status, "lid": log_id}
        )
        await session.commit()
        return result.rowcount > 0


async def delete_log(log_id: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("DELETE FROM attendance_logs WHERE id = :lid"),
            {"lid": log_id}
        )
        await session.commit()
        return result.rowcount > 0


async def fetch_logs(limit: int = 500, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id:
            result = await session.execute(
                text("""
                    SELECT a.id, a.employee_id, e.name, a.status, a.timestamp
                    FROM attendance_logs a
                    LEFT JOIN employees e ON e.employee_id = a.employee_id
                    WHERE e.dealer_id = :did
                    ORDER BY a.timestamp DESC
                    LIMIT :limit
                """),
                {"did": dealer_id, "limit": limit}
            )
        else:
            result = await session.execute(
                text("""
                    SELECT a.id, a.employee_id, e.name, a.status, a.timestamp
                    FROM attendance_logs a
                    LEFT JOIN employees e ON e.employee_id = a.employee_id
                    ORDER BY a.timestamp DESC
                    LIMIT :limit
                """),
                {"limit": limit}
            )
        rows = result.fetchall()
    return [
        {"id": r[0], "employee_id": r[1], "name": r[2] or "Unknown", "status": r[3], "timestamp": str(r[4])}
        for r in rows
    ]


async def fetch_logs_for_employee(employee_id: str, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        check = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        if not check.fetchone():
            return None
        result = await session.execute(
            text("SELECT id, status, timestamp FROM attendance_logs WHERE employee_id = :eid ORDER BY timestamp DESC"),
            {"eid": employee_id}
        )
        rows = result.fetchall()
    return [{"id": r[0], "status": r[1], "timestamp": str(r[2])} for r in rows]


# ---------------------------------------------------------------------------
# Employee management
# ---------------------------------------------------------------------------

async def list_employees():
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT employee_id, name, created_at FROM employees ORDER BY created_at DESC")
        )
        return [{"employee_id": r[0], "name": r[1], "created_at": str(r[2])} for r in result.fetchall()]


async def delete_employee(employee_id: str):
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
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE employees SET name = :name WHERE employee_id = :eid"),
            {"name": new_name, "eid": employee_id}
        )
        await session.commit()
        updated = result.rowcount > 0

    if updated:
        stored_vector = vector_db.get_vector_by_employee_id(employee_id)
        if stored_vector is not None:
            vector_db.upsert(employee_id, new_name, stored_vector)
    return updated


async def update_employee_embedding(employee_id: str, embedding):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT name FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        row = result.fetchone()
    name = row[0] if row else employee_id
    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else list(embedding)
    vector_db.upsert(employee_id, name, embedding_list)
    print(f"[ATTENDANCE] Embedding updated for {employee_id}")
    return True


async def get_employee_status(employee_id: str):
    async with AsyncSessionLocal() as session:
        emp = (await session.execute(
            text("SELECT name, created_at FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )).fetchone()
        if not emp:
            return {"exists": False, "verified": False, "timestamp": None}
        log = (await session.execute(
            text("SELECT timestamp FROM attendance_logs WHERE employee_id = :eid ORDER BY timestamp DESC LIMIT 1"),
            {"eid": employee_id}
        )).fetchone()
    return {
        "exists":        True,
        "name":          emp[0],
        "registered_at": str(emp[1]),
        "verified":      log is not None,
        "timestamp":     str(log[0]) if log else None,
    }


async def employee_exists(employee_id: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        return result.fetchone() is not None
