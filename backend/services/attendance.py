from sqlalchemy import text
from sqlalchemy.future import select
from ..database import AsyncSessionLocal
from .vector_db import QdrantDB
from ..config import settings
from ..models import Employee, AttendanceLog, LocationOverride

import uuid
import numpy as np
from math import radians, sin, cos, sqrt, atan2
from datetime import datetime, timezone

vector_db = QdrantDB()

# Standard target threshold constraint for strict verification matches
MIN_MATCH_SIMILARITY = (
    settings.MATCH_THRESHOLD
    if settings.MATCH_THRESHOLD > 0
    else 0.78
)


# ─────────────────────────────────────────────────────────────
# 📍 GEOFENCING UTILITY
# ─────────────────────────────────────────────────────────────

def calculate_distance(emp_lat: float, emp_lon: float, dealer_lat: float, dealer_lon: float) -> float:
    """
    Haversine formula to calculate distance in meters
    between two GPS coordinates.
    """
    R = 6371000  # Earth radius in meters
    lat1, lon1 = radians(emp_lat), radians(emp_lon)
    lat2, lon2 = radians(dealer_lat), radians(dealer_lon)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    distance = R * 2 * atan2(sqrt(a), sqrt(1 - a))
    return round(distance, 2)


async def validate_employee_location(
    employee_id: str,
    emp_lat: float,
    emp_lon: float
) -> dict:
    """
    Checks if an employee's GPS location is within their dealer's allowed radius.
    Also checks if an active location override exists for this employee.

    Returns:
        {
            "allowed": bool,
            "distance": float,          # meters from dealer
            "overridden": bool,         # True if override was used
            "reason": str               # human-readable result
        }
    """
    async with AsyncSessionLocal() as session:

        # Step 1: Get dealer location via employee's dealer_id
        result = await session.execute(
            text("""
                SELECT d.latitude, d.longitude, d.radius_meters
                FROM dealers d
                JOIN employees e ON e.dealer_id = d.id
                WHERE e.employee_id = :eid
            """),
            {"eid": employee_id}
        )
        row = result.fetchone()

        # No dealer or no location set → skip geo check
        if not row or row[0] is None or row[1] is None:
            print(f"[GEO] No dealer location set for {employee_id} — skipping geo check")
            return {
                "allowed": True,
                "distance": None,
                "overridden": False,
                "reason": "No dealer location configured"
            }

        dealer_lat, dealer_lon, radius = row[0], row[1], row[2] or 100.0
        distance = calculate_distance(emp_lat, emp_lon, dealer_lat, dealer_lon)

        print(f"[GEO] Employee {employee_id} is {distance}m from dealer (allowed: {radius}m)")

        # Step 2: Within range → allow directly
        if distance <= radius:
            return {
                "allowed": True,
                "distance": distance,
                "overridden": False,
                "reason": f"Within allowed range ({distance}m <= {radius}m)"
            }

        # Step 3: Out of range → check for active location override
        now = datetime.now(timezone.utc)
        override_result = await session.execute(
            text("""
                SELECT id, override_latitude, override_longitude, reason
                FROM location_overrides
                WHERE employee_id = :eid
                  AND is_active = true
                  AND (valid_until IS NULL OR valid_until > :now)
                ORDER BY created_at DESC
                LIMIT 1
            """),
            {"eid": employee_id, "now": now}
        )
        override = override_result.fetchone()

        if override:
            override_lat, override_lon = override[1], override[2]
            override_distance = calculate_distance(emp_lat, emp_lon, override_lat, override_lon)

            if override_distance <= radius:
                print(f"[GEO] Override matched for {employee_id} ({override_distance}m from override location)")
                return {
                    "allowed": True,
                    "distance": distance,
                    "overridden": True,
                    "reason": f"Location override active: {override[3]}"
                }

        # Step 4: Truly out of range
        print(f"[GEO] REJECTED: {employee_id} is {distance}m away, exceeds {radius}m radius")
        return {
            "allowed": False,
            "distance": distance,
            "overridden": False,
            "reason": f"Out of allowed range ({distance}m > {radius}m)"
        }


# ─────────────────────────────────────────────────────────────
# 👤 EMPLOYEE REGISTRATION
# ─────────────────────────────────────────────────────────────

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


# ─────────────────────────────────────────────────────────────
# 🔍 FACE VERIFICATION (1:1)
# ─────────────────────────────────────────────────────────────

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


# ─────────────────────────────────────────────────────────────
# 🔍 FACE IDENTIFICATION (1:N)
# ─────────────────────────────────────────────────────────────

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


# ─────────────────────────────────────────────────────────────
# 📋 ATTENDANCE LOGGING
# ─────────────────────────────────────────────────────────────

async def log_attendance(
    employee_id: str,
    status: str = "present",
    latitude: float = None,
    longitude: float = None,
    distance_from_dealer: float = None,
    location_overridden: bool = False
):
    """
    Logs attendance with optional GPS coordinates and override flag.
    """
    async with AsyncSessionLocal() as session:
        try:
            new_log = AttendanceLog(
                employee_id=employee_id,
                status=status,
                latitude=latitude,
                longitude=longitude,
                distance_from_dealer=distance_from_dealer,
                location_overridden=location_overridden
            )
            session.add(new_log)
            await session.commit()
            print(f"[DEBUG] Attendance logged for {employee_id} | location_overridden={location_overridden}")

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
                SELECT id, employee_id, status, timestamp,
                       latitude, longitude, distance_from_dealer, location_overridden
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
                "latitude": r[4],
                "longitude": r[5],
                "distance_from_dealer": r[6],
                "location_overridden": r[7]
            }
            for r in rows
        ]


async def fetch_logs(limit: int = 100, dealer_id: str = None):
    async with AsyncSessionLocal() as session:
        if dealer_id:
            result = await session.execute(
                text("""
                    SELECT al.id, al.employee_id, al.status, al.timestamp,
                           al.latitude, al.longitude, al.distance_from_dealer, al.location_overridden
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
                    SELECT id, employee_id, status, timestamp,
                           latitude, longitude, distance_from_dealer, location_overridden
                    FROM attendance_logs
                    ORDER BY timestamp DESC
                    LIMIT :limit
                """),
                {"limit": limit}
            )
        rows = result.fetchall()
        return [
            {
                "id": r[0],
                "employee_id": r[1],
                "status": r[2],
                "timestamp": str(r[3]),
                "latitude": r[4],
                "longitude": r[5],
                "distance_from_dealer": r[6],
                "location_overridden": r[7]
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


# ─────────────────────────────────────────────────────────────
# 📍 LOCATION OVERRIDE MANAGEMENT
# ─────────────────────────────────────────────────────────────

async def create_location_override(
    employee_id: str,
    dealer_id: str,
    override_lat: float,
    override_lon: float,
    reason: str,
    approved_by: str,
    valid_until=None
) -> dict:
    """
    Admin/dealer grants an employee permission to mark
    attendance from an alternate location.
    """
    async with AsyncSessionLocal() as session:
        override = LocationOverride(
            id=str(uuid.uuid4()),
            employee_id=employee_id,
            dealer_id=dealer_id,
            override_latitude=override_lat,
            override_longitude=override_lon,
            reason=reason,
            approved_by=approved_by,
            is_active=True,
            valid_until=valid_until
        )
        session.add(override)
        await session.commit()
        await session.refresh(override)

        print(f"[OVERRIDE] Created location override for {employee_id} by {approved_by}")
        return {
            "id": override.id,
            "employee_id": employee_id,
            "dealer_id": dealer_id,
            "override_latitude": override_lat,
            "override_longitude": override_lon,
            "reason": reason,
            "approved_by": approved_by,
            "valid_until": str(valid_until) if valid_until else None
        }


async def revoke_location_override(override_id: str) -> bool:
    """Deactivates an existing location override."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE location_overrides SET is_active = false WHERE id = :id"),
            {"id": override_id}
        )
        await session.commit()
        print(f"[OVERRIDE] Revoked override {override_id}")
        return result.rowcount > 0


async def get_active_overrides(dealer_id: str) -> list:
    """Returns all active location overrides under a dealer."""
    async with AsyncSessionLocal() as session:
        now = datetime.now(timezone.utc)
        result = await session.execute(
            text("""
                SELECT lo.id, lo.employee_id, e.name, lo.override_latitude,
                       lo.override_longitude, lo.reason, lo.approved_by,
                       lo.valid_until, lo.created_at
                FROM location_overrides lo
                JOIN employees e ON lo.employee_id = e.employee_id
                WHERE lo.dealer_id = :did
                  AND lo.is_active = true
                  AND (lo.valid_until IS NULL OR lo.valid_until > :now)
                ORDER BY lo.created_at DESC
            """),
            {"did": dealer_id, "now": now}
        )
        rows = result.fetchall()
        return [
            {
                "id": r[0],
                "employee_id": r[1],
                "employee_name": r[2],
                "override_latitude": r[3],
                "override_longitude": r[4],
                "reason": r[5],
                "approved_by": r[6],
                "valid_until": str(r[7]) if r[7] else None,
                "created_at": str(r[8])
            }
            for r in rows
        ]


# ─────────────────────────────────────────────────────────────
# 👥 EMPLOYEE UTILITIES
# ─────────────────────────────────────────────────────────────

async def list_employees():
    async with AsyncSessionLocal() as session:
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


async def delete_employee(employee_id: str):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("DELETE FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.execute(
            text("DELETE FROM attendance_logs WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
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


async def update_employee_embedding(employee_id: str, embedding: np.ndarray | list):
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
    from .vector_db import QdrantDB

    embedding_list = embedding.tolist() if hasattr(embedding, 'tolist') else list(embedding)

    qdrant = QdrantDB()
    hits = await qdrant.search(embedding_list, threshold=threshold)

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


# ─────────────────────────────────────────────────────────────
# 🚨 SPOOF LOGGING
# ─────────────────────────────────────────────────────────────

async def log_spoof_attempt(
    employee_id: str = None,
    similarity_score: float = None,
    failure_reason: str = "SPOOF_DETECTED",
    latitude: float = None,
    longitude: float = None
):
    """Logs every spoof/failed scan attempt with optional GPS coordinates."""
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO verification_logs
                    (id, employee_id, success, similarity_score, failure_reason, latitude, longitude, timestamp)
                VALUES
                    (:id, :eid, false, :score, :reason, :lat, :lon, NOW())
            """),
            {
                "id": str(uuid.uuid4()),
                "eid": employee_id,
                "score": similarity_score,
                "reason": failure_reason,
                "lat": latitude,
                "lon": longitude
            }
        )
        await session.commit()
    print(f"[DB] Spoof attempt logged for employee {employee_id} | reason={failure_reason}")

async def log_verification_success(
    employee_id: str,
    similarity_score: float = None,
    latitude: float = None,
    longitude: float = None
):
    """Logs every successful face verification for audit and spoof-rate tracking."""
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO verification_logs
                    (id, employee_id, success, similarity_score, failure_reason, latitude, longitude, timestamp)
                VALUES
                    (:id, :eid, true, :score, NULL, :lat, :lon, NOW())
            """),
            {
                "id": str(uuid.uuid4()),
                "eid": employee_id,
                "score": similarity_score,
                "lat": latitude,
                "lon": longitude
            }
        )
        await session.commit()
    print(f"[DB] Successful verification logged for {employee_id} | score={similarity_score}")