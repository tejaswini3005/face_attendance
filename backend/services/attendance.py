from sqlalchemy import text
from sqlalchemy.future import select
from ..database import AsyncSessionLocal
from .vector_db import QdrantDB
from ..config import settings
from ..models import Employee, AttendanceLog

import numpy as np

vector_db = QdrantDB()

# Standard target threshold constraint for strict verification matches
MIN_MATCH_SIMILARITY = (
    settings.MATCH_THRESHOLD
    if settings.MATCH_THRESHOLD > 0
    else 0.78
)


async def register_employee(
    employee_id: str,
    name: str,
    embedding: np.ndarray | list,
    dealer_id: str
):
    """
    Registers employee in SQL DB and stores face embedding in Qdrant.
    """

    # Safely convert embedding to standard list
    embedding_list = (
        embedding.tolist()
        if hasattr(embedding, "tolist")
        else list(embedding)
    )

    async with AsyncSessionLocal() as session:
        try:
            # ───────────────────────────────────────────────────────────────
            # 1. Create Employee ORM object
            # ───────────────────────────────────────────────────────────────
            new_employee = Employee(
                employee_id=employee_id,  # 👈 FIXED
                name=name,
                dealer_id=dealer_id,
                has_face_registered=True
            )

            session.add(new_employee)

            # ───────────────────────────────────────────────────────────────
            # 2. Store embedding in Qdrant
            # ───────────────────────────────────────────────────────────────
            vector_db.upsert(employee_id, name, embedding_list)

            # ───────────────────────────────────────────────────────────────
            # 3. Commit only if both succeed
            # ───────────────────────────────────────────────────────────────
            await session.commit()

            print(
                f"[DEBUG] Registered employee "
                f"{employee_id} with embedding"
            )

        except Exception as e:
            # Rollback DB transaction if anything fails
            await session.rollback()

            print(
                f"[ERROR] Failed to register "
                f"employee {employee_id}: {e}"
            )

            raise e


async def verify_employee_face(
    employee_id: str,
    current_embedding: np.ndarray,
    threshold: float = MIN_MATCH_SIMILARITY
):
    """
    Performs 1:1 verification checking the specified employee profile.
    Saves massive overhead computing data comparisons on low-spec hardware.
    """

    # Step 1: Ensure employee exists
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                SELECT name
                FROM employees
                WHERE employee_id = :eid
                """
            ),
            {"eid": employee_id}
        )

        row = result.fetchone()

        if not row:
            print(
                f"[DEBUG] Verification rejected: "
                f"Employee ID '{employee_id}' "
                f"does not exist in Database."
            )
            return None

        employee_name = row[0]

    # Step 2: Fetch embedding from Qdrant
    stored_vectors = vector_db.get_all_vectors_by_employee_id(employee_id)

    # Fallback to single primary vector if scroll returned nothing
    if not stored_vectors:
        stored_vector = vector_db.get_vector_by_employee_id(employee_id)
        if stored_vector is not None:
            stored_vectors = [stored_vector]

    if not stored_vectors:
        print(
            f"[DEBUG] Verification rejected: "
            f"No vector embedding registered "
            f"for Employee ID '{employee_id}'."
        )
        return None

    # Convert safely to numpy arrays
    current_embedding = np.array(
        current_embedding,
        dtype=np.float32
    ).flatten()

    # Step 3: Cosine similarity across all registered templates
    best_similarity = -1.0
    for stored_vector in stored_vectors:
        stored_vector = np.array(stored_vector, dtype=np.float32)
        sim = float(np.dot(current_embedding, stored_vector))
        if sim > best_similarity:
            best_similarity = sim

    similarity = best_similarity
    distance = 1.0 - similarity

    print(
        f"[DEBUG] 1:1 Verification score calculated "
        f"for {employee_id} ({employee_name}): "
        f"Similarity={similarity:.4f} (across {len(stored_vectors)} template(s))"
    )

    # Step 4: Threshold evaluation
    if similarity >= threshold:
        print(
            f"[DEBUG] Face Verified! "
            f"Match score {similarity:.4f} "
            f"satisfies threshold limit requirement."
        )

        return {
            "employee_id": employee_id,
            "name": employee_name,
            "distance": distance,
            "similarity": similarity,
            "verified": True
        }

    else:
        print(
            f"[DEBUG] Face Rejected: "
            f"Match score {similarity:.4f} "
            f"falls below required threshold "
            f"({threshold:.2f})."
        )

        return {
            "employee_id": employee_id,
            "name": employee_name,
            "distance": distance,
            "similarity": similarity,
            "verified": False
        }


async def identify_employee_face(
    current_embedding: np.ndarray,
    threshold: float = MIN_MATCH_SIMILARITY
):
    """
    1:N Search:
    Finds the closest matching face across the entire vector DB.
    Used when the user doesn't provide an LMS ID upfront.
    """

    # Convert embedding safely to standard list
    current_embedding_list = (
        current_embedding.tolist()
        if hasattr(current_embedding, "tolist")
        else list(current_embedding)
    )

    # Search entire Qdrant DB
    hits = await vector_db.search(current_embedding_list, threshold=threshold)
    # No matches found
    if not hits:
        print(
            "[DEBUG] 1:N Search: "
            "No faces found in DB."
        )

        return {
            "verified": False
        }

    similarity = hits.get("score", 0.0)

    # Threshold validation
    if similarity >= threshold:

        employee_id = hits.get("employee_id")

        # Ensure employee exists in SQL DB
        async with AsyncSessionLocal() as session:

            result = await session.execute(
                text(
                    """
                    SELECT name
                    FROM employees
                    WHERE employee_id = :eid
                    """
                ),
                {"eid": employee_id}
            )

            row = result.fetchone()

            if not row:
                return {
                    "verified": False
                }

            employee_name = row[0]

        print(
            f"[DEBUG] 1:N Search Match: "
            f"Found {employee_id} "
            f"({employee_name}) "
            f"with score {similarity:.4f}"
        )

        return {
            "employee_id": employee_id,
            "name": employee_name,
            "distance": 1.0 - similarity,
            "similarity": similarity,
            "verified": True
        }

    print(
        f"[DEBUG] 1:N Search Rejected: "
        f"Best match score {similarity:.4f} "
        f"is below threshold "
        f"({threshold:.2f})."
    )

    return {
        "verified": False
    }

async def log_attendance(
    employee_id: str,
    status: str = "present"
):
    async with AsyncSessionLocal() as session:
        try:
            # ORM automatically handles UUID generation
            new_log = AttendanceLog(
                employee_id=employee_id,
                status=status
            )

            session.add(new_log)

            await session.commit()

            print(
                f"[DEBUG] Attendance logged "
                f"for {employee_id}"
            )

        except Exception as e:
            await session.rollback()

            print(
                f"[ERROR] Failed to log "
                f"attendance: {e}"
            )

            raise e

async def fetch_logs_for_employee(employee_id: str, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        # If dealer, verify this employee belongs to them
        if dealer_id:
            ownership = await session.execute(
                text("SELECT 1 FROM employees WHERE employee_id = :eid AND dealer_id = :did"),
                {"eid": employee_id, "did": dealer_id}
            )
            if not ownership.fetchone():
                return None  # Employee not found under this dealer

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
            {"id": r[0], "employee_id": r[1], "status": r[2], "timestamp": str(r[3])}
            for r in rows
        ]

async def fetch_logs(limit: int = 100, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id:
            result = await session.execute(
                text("""
                    SELECT al.id, al.employee_id, al.status, al.timestamp
                    FROM attendance_logs al
                    JOIN employees e ON al.employee_id = e.employee_id
                    WHERE e.dealer_id = :dealer_id
                    ORDER BY al.timestamp DESC
                    LIMIT :limit
                """),
                {"limit": limit, "dealer_id": dealer_id}
            )
        else:
            result = await session.execute(
                text("""
                    SELECT id, employee_id, status, timestamp
                    FROM attendance_logs
                    ORDER BY timestamp DESC
                    LIMIT :limit
                """),
                {"limit": limit}
            )
        rows = result.fetchall()
        return [
            {"id": r[0], "employee_id": r[1], "status": r[2], "timestamp": str(r[3])}
            for r in rows
        ]

async def create_manual_log(employee_id: str, status: str) -> dict:
    # Verify employee exists first
    async with AsyncSessionLocal() as session:
        emp_result = await session.execute(
            text("SELECT 1 FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        if not emp_result.fetchone():
            raise ValueError(f"Employee with LMS ID {employee_id} does not exist.")
            
        # Insert new attendance log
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


async def list_employees():
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                SELECT employee_id, name, created_at
                FROM employees
                ORDER BY created_at DESC
                """
            )
        )

        return [
            {
                "employee_id": r[0],
                "name": r[1],
                "created_at": str(r[2])
            }
            for r in result.fetchall()
        ]


async def delete_employee(employee_id: str):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text(
                "DELETE FROM employees "
                "WHERE employee_id = :eid"
            ),
            {"eid": employee_id}
        )

        await session.execute(
            text(
                "DELETE FROM attendance_logs "
                "WHERE employee_id = :eid"
            ),
            {"eid": employee_id}
        )

        await session.commit()

    try:
        vector_db.delete(employee_id)

        print(
            f"[DEBUG] Deleted employee "
            f"{employee_id} from Qdrant"
        )

    except Exception as e:
        print(
            f"[ERROR] Failed to delete "
            f"from Qdrant: {e}"
        )

    return True


async def update_employee_name(
    employee_id: str,
    new_name: str
):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                UPDATE employees
                SET name = :name
                WHERE employee_id = :eid
                """
            ),
            {
                "name": new_name,
                "eid": employee_id
            }
        )

        await session.commit()

        return result.rowcount > 0


async def update_employee_embedding(
    employee_id: str,
    embedding: np.ndarray | list
):
    # Fetch employee's actual name from SQL database to preserve it in Qdrant
    employee_name = "Unknown"
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT name FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        row = result.fetchone()
        if row:
            employee_name = row[0]

    emb_list = embedding.tolist() if hasattr(embedding, "tolist") else list(embedding)
    vector_db.upsert(employee_id, employee_name, emb_list)

    return True


async def get_employee_status(employee_id: str):
    async with AsyncSessionLocal() as session:

        emp_result = await session.execute(
            text(
                """
                SELECT name, created_at
                FROM employees
                WHERE employee_id = :eid
                """
            ),
            {"eid": employee_id}
        )

        emp = emp_result.fetchone()

        if not emp:
            return {
                "exists": False,
                "verified": False,
                "timestamp": None
            }

        log_result = await session.execute(
            text(
                """
                SELECT timestamp
                FROM attendance_logs
                WHERE employee_id = :eid
                ORDER BY timestamp DESC
                LIMIT 1
                """
            ),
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
            text(
                """
                SELECT 1
                FROM employees
                WHERE employee_id = :eid
                """
            ),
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
    hits = await qdrant.search(embedding_list, threshold=threshold)
    
    # 3. Block if the score exceeds the threshold
    if hits and hits.get("score", 0.0) >= threshold:
        emp_id = hits.get("employee_id")
        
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
async def log_spoof_attempt(employee_id: str = None, similarity_score: float = None, failure_reason: str = 'SPOOF_DETECTED'):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text('INSERT INTO verification_logs (id, employee_id, success, similarity_score, failure_reason, timestamp) VALUES (:id, :eid, false, :score, :reason, NOW())'),
            {'id': str(__import__("uuid").uuid4()), 'eid': employee_id, 'score': similarity_score, 'reason': failure_reason}
        )
        await session.commit()
    print(f'[DB] Spoof attempt logged for employee {employee_id}')
