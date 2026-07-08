from sqlalchemy import text
from sqlalchemy.future import select
from ..database import AsyncSessionLocal
from .vector_db import QdrantDB
from ..config import settings
from ..models import Employee, AttendanceLog

import uuid
import numpy as np
from datetime import datetime, timezone

vector_db = QdrantDB()

# Standard target threshold constraint for strict verification matches
MIN_MATCH_SIMILARITY = (
    settings.MATCH_THRESHOLD
    if settings.MATCH_THRESHOLD > 0
    else 0.78
)


# 👤 EMPLOYEE REGISTRATION


async def register_employee(
    employee_id: str,
    name: str,
    embedding: np.ndarray | list,
    dealer_id: str
):
    """
    Registers employee in SQL DB and stores face embedding in Qdrant.
    """
    embedding_list = (
        embedding.tolist()
        if hasattr(embedding, "tolist")
        else list(embedding)
    )

    async with AsyncSessionLocal() as session:
        try:
            new_employee = Employee(
                employee_id=employee_id,
                name=name,
                dealer_id=dealer_id,
                has_face_registered=True
            )
            session.add(new_employee)
            vector_db.upsert(employee_id, name, embedding_list)
            await session.commit()
            print(f"[DEBUG] Registered employee {employee_id} with embedding")

        except Exception as e:
            await session.rollback()
            print(f"[ERROR] Failed to register employee {employee_id}: {e}")
            raise e


# 🔍 FACE VERIFICATION (1:1)


async def verify_employee_face(
    employee_id: str,
    current_embedding: np.ndarray,
    threshold: float = MIN_MATCH_SIMILARITY
):
    """
    Performs 1:1 verification checking the specified employee profile.
    """
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT name FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        row = result.fetchone()
        if not row:
            print(f"[DEBUG] Verification rejected: Employee ID '{employee_id}' not found in DB.")
            return None
        employee_name = row[0]

    stored_vectors = vector_db.get_all_vectors_by_employee_id(employee_id)
    if not stored_vectors:
        stored_vector = vector_db.get_vector_by_employee_id(employee_id)
        if stored_vector is not None:
            stored_vectors = [stored_vector]

    if not stored_vectors:
        print(f"[DEBUG] Verification rejected: No vector embedding for Employee ID '{employee_id}'.")
        return None

    current_embedding = np.array(current_embedding, dtype=np.float32).flatten()

    best_similarity = -1.0
    for stored_vector in stored_vectors:
        stored_vector = np.array(stored_vector, dtype=np.float32)
        sim = float(np.dot(current_embedding, stored_vector))
        if sim > best_similarity:
            best_similarity = sim

    similarity = best_similarity
    distance = 1.0 - similarity

    print(
        f"[DEBUG] 1:1 Verification for {employee_id} ({employee_name}): "
        f"Similarity={similarity:.4f} across {len(stored_vectors)} template(s)"
    )

    verified = similarity >= threshold
    print(
        f"[DEBUG] {'Face Verified!' if verified else 'Face Rejected:'} "
        f"Score {similarity:.4f} vs threshold {threshold:.2f}"
    )

    return {
        "employee_id": employee_id,
        "name": employee_name,
        "distance": distance,
        "similarity": similarity,
        "verified": verified
    }


# 🔍 FACE IDENTIFICATION (1:N)


async def identify_employee_face(
    current_embedding: np.ndarray,
    threshold: float = MIN_MATCH_SIMILARITY
):
    """
    1:N Search: Finds the closest matching face across the entire vector DB.
    Used when the user doesn't provide an LMS ID upfront.
    """
    current_embedding_list = (
        current_embedding.tolist()
        if hasattr(current_embedding, "tolist")
        else list(current_embedding)
    )

    hits = await vector_db.search(current_embedding_list, threshold=threshold)

    if not hits:
        print("[DEBUG] 1:N Search: No faces found in DB.")
        return {"verified": False}

    similarity = hits.get("score", 0.0)

    if similarity >= threshold:
        employee_id = hits.get("employee_id")

        async with AsyncSessionLocal() as session:
            result = await session.execute(
                text("SELECT name FROM employees WHERE employee_id = :eid"),
                {"eid": employee_id}
            )
            row = result.fetchone()
            if not row:
                return {"verified": False}
            employee_name = row[0]

        print(f"[DEBUG] 1:N Match: {employee_id} ({employee_name}) score={similarity:.4f}")
        return {
            "employee_id": employee_id,
            "name": employee_name,
            "distance": 1.0 - similarity,
            "similarity": similarity,
            "verified": True
        }

    print(f"[DEBUG] 1:N Rejected: Best score {similarity:.4f} below threshold {threshold:.2f}")
    return {"verified": False}


# 📋 ATTENDANCE LOGGING


async def log_attendance(
    employee_id: str,
    status: str = "present",
):
    async with AsyncSessionLocal() as session:
        try:
            new_log = AttendanceLog(
                employee_id=employee_id,
                status=status,
            )
            session.add(new_log)
            await session.commit()
            print(f"[DEBUG] Attendance logged for {employee_id}")

        except Exception as e:
            await session.rollback()
            print(f"[ERROR] Failed to log attendance: {e}")
            raise e


async def fetch_logs_for_employee(employee_id: str, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id:
            ownership = await session.execute(
                text("SELECT 1 FROM employees WHERE employee_id = :eid AND dealer_id = :did"),
                {"eid": employee_id, "did": dealer_id}
            )
            if not ownership.fetchone():
                return None

        result = await session.execute(
            text("""
                SELECT id, employee_id, status, timestamp
                FROM attendance_logs
                WHERE employee_id = :employee_id
                ORDER BY timestamp DESC
            """),
            {"employee_id": employee_id}
        )
        rows = result.fetchall()
        if not rows:
            return None
        return [
            {
                "id": r[0],
                "employee_id": r[1],
                "status": r[2],
                "timestamp": str(r[3]),
            }
            for r in rows
        ]


async def fetch_logs(limit: int = 100, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        limit_clause = "LIMIT :limit" if limit is not None else ""
        params = {"dealer_id": dealer_id} if dealer_id else {}
        if limit is not None:
            params["limit"] = limit

        if dealer_id:
            result = await session.execute(
                text(f"""
                    SELECT al.id, al.employee_id, al.status, al.timestamp
                    FROM attendance_logs al
                    JOIN employees e ON al.employee_id = e.employee_id
                    WHERE e.dealer_id = :dealer_id
                    ORDER BY al.timestamp DESC
                    {limit_clause}
                """),
                params
            )
        else:
            result = await session.execute(
                text(f"""
                    SELECT id, employee_id, status, timestamp
                    FROM attendance_logs
                    ORDER BY timestamp DESC
                    {limit_clause}
                """),
                params
            )
        rows = result.fetchall()
        return [
            {
                "id": r[0],
                "employee_id": r[1],
                "status": r[2],
                "timestamp": str(r[3]),
            }
            for r in rows
        ]


async def create_manual_log(employee_id: str, status: str) -> dict:
    async with AsyncSessionLocal() as session:
        emp_result = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        if not emp_result.fetchone():
            raise ValueError(f"Employee with LMS ID {employee_id} does not exist.")

        new_log = AttendanceLog(
            employee_id=employee_id,
            status=status
        )
        session.add(new_log)
        await session.commit()
        await session.refresh(new_log)
        return {
            "id": new_log.id,
            "employee_id": new_log.employee_id,
            "status": new_log.status,
            "timestamp": str(new_log.timestamp)
        }


async def update_log_status(log_id: str, new_status: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE attendance_logs SET status = :status WHERE id = :id"),
            {"status": new_status, "id": log_id}
        )
        await session.commit()
        return result.rowcount > 0


async def delete_log(log_id: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("DELETE FROM attendance_logs WHERE id = :id"),
            {"id": log_id}
        )
        await session.commit()
        return result.rowcount > 0


# 👥 EMPLOYEE UTILITIES


async def list_employees(dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id:
            result = await session.execute(
                text("""
                    SELECT employee_id, name, created_at
                    FROM employees
                    WHERE dealer_id = :dealer_id
                    ORDER BY created_at DESC
                """),
                {"dealer_id": dealer_id}
            )
        else:
            result = await session.execute(
                text("""
                    SELECT employee_id, name, created_at
                    FROM employees
                    ORDER BY created_at DESC
                """)
            )
        return [
            {"employee_id": r[0], "name": r[1], "created_at": str(r[2])}
            for r in result.fetchall()
        ]


async def _owned_by_dealer(session, employee_id: str, dealer_id: str) -> bool:
    result = await session.execute(
        text("SELECT 1 FROM employees WHERE employee_id = :eid AND dealer_id = :did"),
        {"eid": employee_id, "did": dealer_id}
    )
    return result.fetchone() is not None


async def delete_employee(employee_id: str, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id and not await _owned_by_dealer(session, employee_id, dealer_id):
            return False

        # Delete child rows first to satisfy FK constraints
        await session.execute(
            text("DELETE FROM verification_logs WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.execute(
            text("DELETE FROM attendance_logs WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        result = await session.execute(
            text("DELETE FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.commit()
        if result.rowcount == 0:
            return False

    try:
        vector_db.delete(employee_id)
        print(f"[DEBUG] Deleted employee {employee_id} from Qdrant")
    except Exception as e:
        print(f"[ERROR] Failed to delete from Qdrant: {e}")

    return True


async def update_employee_name(employee_id: str, new_name: str, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id and not await _owned_by_dealer(session, employee_id, dealer_id):
            return False

        result = await session.execute(
            text("UPDATE employees SET name = :name WHERE employee_id = :eid"),
            {"name": new_name, "eid": employee_id}
        )
        await session.commit()
        return result.rowcount > 0


async def update_employee_embedding(employee_id: str, embedding: np.ndarray | list, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id and not await _owned_by_dealer(session, employee_id, dealer_id):
            return False

        result = await session.execute(
            text("SELECT name FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        row = result.fetchone()
        employee_name = row[0] if row else "Unknown"

    emb_list = embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
    vector_db.upsert(employee_id, employee_name, emb_list)
    return True


async def get_employee_status(employee_id: str, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id:
            emp_result = await session.execute(
                text("SELECT name, created_at FROM employees WHERE employee_id = :eid AND dealer_id = :did"),
                {"eid": employee_id, "did": dealer_id}
            )
        else:
            emp_result = await session.execute(
                text("SELECT name, created_at FROM employees WHERE employee_id = :eid"),
                {"eid": employee_id}
            )
        emp = emp_result.fetchone()
        if not emp:
            return {"exists": False, "verified": False, "timestamp": None}

        log_result = await session.execute(
            text("""
                SELECT timestamp FROM attendance_logs
                WHERE employee_id = :eid
                ORDER BY timestamp DESC LIMIT 1
            """),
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


async def find_employee_by_embedding(embedding, threshold: float = MIN_MATCH_SIMILARITY):
    """Searches for an existing face in the DB to prevent duplicates."""
    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else list(embedding)

    hits = await vector_db.search(embedding_list, threshold=threshold)

    if hits and hits.get("score", 0.0) >= threshold:
        emp_id = hits.get("employee_id")
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                text("SELECT name FROM employees WHERE employee_id = :eid"),
                {"eid": emp_id}
            )
            row = result.fetchone()
            name = row[0] if row else "Unknown"
        return {"employee_id": emp_id, "name": name}

    return None


# 🚨 SPOOF LOGGING


async def log_spoof_attempt(
    employee_id: str = None,
    similarity_score: float = None,
    failure_reason: str = "SPOOF_DETECTED",
):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO verification_logs
                    (id, employee_id, success, similarity_score, failure_reason, timestamp)
                VALUES
                    (:id, :eid, false, :score, :reason, NOW())
            """),
            {
                "id": str(uuid.uuid4()),
                "eid": employee_id,
                "score": similarity_score,
                "reason": failure_reason,
            }
        )
        await session.commit()
    print(f"[DB] Spoof attempt logged for employee {employee_id} | reason={failure_reason}")

async def log_verification_success(
    employee_id: str,
    similarity_score: float = None,
):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO verification_logs
                    (id, employee_id, success, similarity_score, failure_reason, timestamp)
                VALUES
                    (:id, :eid, true, :score, NULL, NOW())
            """),
            {
                "id": str(uuid.uuid4()),
                "eid": employee_id,
                "score": similarity_score,
            }
        )
        await session.commit()
    print(f"[DB] Successful verification logged for {employee_id} | score={similarity_score}")