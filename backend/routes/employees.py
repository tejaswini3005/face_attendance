from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
import numpy as np
import cv2
import uuid
import time

from ..auth import get_current_user, require_role, require_permission
from ..services.model_loader import detector, recognizer
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..services.attendance import (
    register_employee,
    list_employees,
    delete_employee,
    update_employee_name,
    update_employee_embedding,
    get_employee_status,
    employee_exists,
    find_employee_by_embedding,
    create_location_override,
    revoke_location_override,
    get_active_overrides,
)
from ..config import settings
from ..utils.alignment import crop_face_with_landmarks_with_origin, get_face_landmarks

router = APIRouter()


# ─────────────────────────────────────────────────────────────
# 📦 REQUEST SCHEMAS
# ─────────────────────────────────────────────────────────────

class UpdateDealerLocationRequest(BaseModel):
    latitude: float
    longitude: float
    radius_meters: Optional[float] = 100.0


class LocationOverrideRequest(BaseModel):
    employee_id: str
    override_latitude: float
    override_longitude: float
    reason: str
    valid_until: Optional[str] = None


# ─────────────────────────────────────────────────────────────
# 🛠️ INTERNAL HELPERS
# ─────────────────────────────────────────────────────────────

def _get_robust_landmarks(img, bbox, yolo_kpts, debug_id=""):
    """Fallback chain: YOLO → MediaPipe → geometry. Never returns NaN."""

    if yolo_kpts is not None:
        kpts = np.array(yolo_kpts, dtype=np.float32)
        if kpts.ndim == 1:
            if kpts.size == 10:
                kpts = kpts.reshape(5, 2)
            elif kpts.size == 15:
                kpts = kpts.reshape(5, 3)[:, :2]
        if kpts.ndim == 2 and kpts.shape == (5, 3):
            kpts = kpts[:, :2]
        if kpts.shape == (5, 2) and not np.isnan(kpts).any():
            x1, y1, x2, y2 = bbox
            if np.all(kpts >= [x1, y1]) and np.all(kpts <= [x2, y2]):
                return kpts

    try:
        mp_kpts = get_face_landmarks(img)
        if mp_kpts is not None:
            kpts = np.array([
                mp_kpts["left_eye"], mp_kpts["right_eye"], mp_kpts["nose"],
                mp_kpts["mouth_left"], mp_kpts["mouth_right"]
            ], dtype=np.float32) if isinstance(mp_kpts, dict) else np.array(mp_kpts, dtype=np.float32)
            if not np.isnan(kpts).any():
                print(f"[RECOVERY:{debug_id}] MediaPipe landmarks obtained.")
                return kpts
    except Exception as e:
        print(f"[WARN:{debug_id}] MediaPipe fallback failed: {e}")

    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    print(f"[RECOVERY:{debug_id}] Using geometric landmark estimation.")
    return np.array([
        [x1 + 0.35 * w, y1 + 0.35 * h],
        [x1 + 0.65 * w, y1 + 0.35 * h],
        [x1 + 0.50 * w, y1 + 0.55 * h],
        [x1 + 0.40 * w, y1 + 0.80 * h],
        [x1 + 0.60 * w, y1 + 0.80 * h]
    ], dtype=np.float32)


def _decode_image(contents: bytes) -> np.ndarray:
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Invalid or corrupt image file")
    return img


def _extract_embedding(img: np.ndarray, debug_id: str = "NO_ID", check_liveness: bool = False):
    """Full pipeline: detect → liveness → align → embed."""
    detection = detector.detect(img, debug_id=debug_id)
    if not detection:
        raise HTTPException(400, "No face detected in image")

    bbox = detection["bbox"]
    x1, y1, x2, y2 = map(int, bbox)

    kpts_abs = _get_robust_landmarks(img, bbox, detection.get("keypoints_5"), debug_id)

    if check_liveness:
        is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
        if not is_real:
            reason = spoof_details.get("reason", "Spoof detected")
            print(f"[REJECT:{debug_id}] Liveness failed: {reason}")
            raise HTTPException(400, f"Liveness check failed: {reason}")
        print(f"[LIVENESS:{debug_id}] Passed")

    if kpts_abs.ndim == 1:
        kpts_abs = kpts_abs.reshape(5, -1)
    kpts_abs = kpts_abs[:, :2]

    h, w = img.shape[:2]
    face_crop = img[max(0, y1):min(h, y2), max(0, x1):min(w, x2)]
    if face_crop.size == 0:
        raise HTTPException(400, "Invalid face boundaries calculated.")

    crop_origin = np.array([max(0, x1), max(0, y1)], dtype=np.float32)
    keypoints_rel = kpts_abs - crop_origin
    return recognizer.get_embedding(face_crop, keypoints_rel, debug_id=debug_id)


# ─────────────────────────────────────────────────────────────
# 👤 EMPLOYEE REGISTRATION
# ─────────────────────────────────────────────────────────────

@router.post("/register")
async def register(
    employee_id: str = Form(...),
    name: str = Form(...),
    files: List[UploadFile] = File(...),
    current_user=Depends(require_permission("can_add_employee"))
):
    debug_id = str(uuid.uuid4())[:8] if settings.DEBUG else "PROD"
    t0 = time.perf_counter()

    employee_id = employee_id.strip()
    if not employee_id.isdigit() or len(employee_id) != 6:
        raise HTTPException(400, "LMS ID must be exactly 6 digits")

    name = name.strip()
    if len(name.split()) < 2:
        raise HTTPException(400, "Please enter full name (first + last)")

    if await employee_exists(employee_id):
        raise HTTPException(400, f"Employee with ID {employee_id} already exists")

    embeddings = []
    for idx, file in enumerate(files):
        try:
            img = _decode_image(await file.read())
            emb = _extract_embedding(img, debug_id=f"{debug_id}_{idx}", check_liveness=True)
            embeddings.append(emb)
        except HTTPException as e:
            print(f"[REGISTER:{debug_id}] Image {idx} failed: {e.detail}")

    if not embeddings:
        raise HTTPException(400, "No valid live faces found in uploaded photos")

    summed = np.sum(embeddings, axis=0)
    averaged_embedding = (summed / np.linalg.norm(summed)).tolist()

    existing = await find_employee_by_embedding(averaged_embedding)
    if existing:
        raise HTTPException(
            400,
            f"Face already belongs to {existing['name']} ({existing['employee_id']})"
        )

    all_templates = [averaged_embedding] + [
        emb.tolist() if hasattr(emb, "tolist") else list(emb)
        for emb in embeddings
    ]

    await register_employee(employee_id, name, all_templates, current_user["id"])

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[REGISTER:{debug_id}] ✅ {employee_id} ({name}) registered in {elapsed}ms")

    return {
        "status":      "success",
        "message":     f"Successfully registered {name}",
        "employee_id": employee_id,
        "photos_used": len(embeddings),
        "elapsed_ms":  elapsed
    }


# ─────────────────────────────────────────────────────────────
# 📋 LIST / GET EMPLOYEES
# ─────────────────────────────────────────────────────────────

@router.get("/employees")
async def get_all_employees(user=Depends(get_current_user)):
    return await list_employees()


@router.get("/employees/{emp_id}")
async def get_employee(emp_id: str, user=Depends(get_current_user)):
    status = await get_employee_status(emp_id)
    if not status.get("exists"):
        raise HTTPException(404, f"Employee {emp_id} not found")
    return status


# ─────────────────────────────────────────────────────────────
# 🗑️ DELETE EMPLOYEE
# ─────────────────────────────────────────────────────────────

@router.delete("/employees/{emp_id}")
async def remove_employee(
    emp_id: str,
    _=Depends(require_permission("can_delete_employee"))
):
    success = await delete_employee(emp_id)
    if not success:
        raise HTTPException(404, f"Employee {emp_id} not found")
    return {"message": f"Employee {emp_id} deleted successfully"}


# ─────────────────────────────────────────────────────────────
# ✏️ UPDATE EMPLOYEE NAME
# ─────────────────────────────────────────────────────────────

@router.put("/employees/{emp_id}/name")
async def update_name(
    emp_id: str,
    name: str = Form(...),
    _=Depends(require_permission("can_add_employee"))
):
    name = name.strip()
    if len(name.split()) < 2:
        raise HTTPException(400, "Please enter full name (first + last)")

    success = await update_employee_name(emp_id, name)
    if not success:
        raise HTTPException(404, f"Employee {emp_id} not found")
    return {"message": f"Name updated to '{name}' for employee {emp_id}"}


# ─────────────────────────────────────────────────────────────
# 📸 UPDATE EMPLOYEE FACE
# ─────────────────────────────────────────────────────────────

@router.put("/employees/{emp_id}/face")
async def update_face(
    emp_id: str,
    files: List[UploadFile] = File(...),
    _=Depends(require_permission("can_update_face_id"))
):
    debug_id = str(uuid.uuid4())[:8]
    print(f"\n[UPDATE FACE:{debug_id}] Updating face for {emp_id}")

    if not await employee_exists(emp_id):
        raise HTTPException(404, f"Employee {emp_id} not found")

    embeddings_list = []
    failed = 0

    for idx, file in enumerate(files):
        try:
            img = _decode_image(await file.read())
            emb = _extract_embedding(img, debug_id=f"{debug_id}_{idx}", check_liveness=True)
            embeddings_list.append(emb)
        except HTTPException as e:
            print(f"[UPDATE FACE:{debug_id}] Image {idx} failed: {e.detail}")
            failed += 1

    if not embeddings_list:
        raise HTTPException(400, f"No valid live faces found in {failed} image(s)")

    summed = np.sum(embeddings_list, axis=0)
    robust_embedding = (summed / np.linalg.norm(summed)).tolist()

    existing = await find_employee_by_embedding(robust_embedding)
    if existing and existing["employee_id"] != emp_id:
        raise HTTPException(
            400,
            f"Cannot update face — face already belongs to {existing['name']} ({existing['employee_id']})"
        )

    all_templates = [robust_embedding] + [
        emb.tolist() if hasattr(emb, "tolist") else list(emb)
        for emb in embeddings_list
    ]

    success = await update_employee_embedding(emp_id, all_templates)
    if not success:
        raise HTTPException(500, "Database update failed")

    print(f"[UPDATE FACE:{debug_id}] ✅ Face updated for {emp_id} ({len(embeddings_list)} photos)")
    return {
        "message":       f"Face updated for employee {emp_id}",
        "photos_used":   len(embeddings_list),
        "photos_failed": failed,
    }


# ─────────────────────────────────────────────────────────────
# 📍 DEALER LOCATION MANAGEMENT
# ─────────────────────────────────────────────────────────────

@router.put("/dealer/location")
async def update_dealer_location(
    body: UpdateDealerLocationRequest,
    current_user=Depends(get_current_user)
):
    if current_user["role"] not in ("dealer", "admin", "superadmin"):
        raise HTTPException(403, "Only dealers or admins can set location")

    from ..database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("""
                UPDATE dealers
                SET latitude = :lat,
                    longitude = :lon,
                    radius_meters = :radius
                WHERE id = :dealer_id
            """),
            {
                "lat":       body.latitude,
                "lon":       body.longitude,
                "radius":    body.radius_meters,
                "dealer_id": current_user["id"]
            }
        )
        await session.commit()

        if result.rowcount == 0:
            raise HTTPException(404, "Dealer not found")

    print(
        f"[LOCATION] Dealer {current_user['id']} set location: "
        f"({body.latitude}, {body.longitude}) radius={body.radius_meters}m"
    )

    return {
        "status":        "success",
        "message":       "Dealer location updated successfully",
        "latitude":      body.latitude,
        "longitude":     body.longitude,
        "radius_meters": body.radius_meters
    }


@router.get("/dealer/location")
async def get_dealer_location(current_user=Depends(get_current_user)):
    from ..database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT latitude, longitude, radius_meters FROM dealers WHERE id = :id"),
            {"id": current_user["id"]}
        )
        row = result.fetchone()

    if not row:
        raise HTTPException(404, "Dealer not found")

    return {
        "latitude":      row[0],
        "longitude":     row[1],
        "radius_meters": row[2],
        "location_set":  row[0] is not None and row[1] is not None
    }


# ─────────────────────────────────────────────────────────────
# 📍 LOCATION OVERRIDE MANAGEMENT (Dealer → Employee)
# ─────────────────────────────────────────────────────────────

@router.post("/employees/{emp_id}/location-override")
async def grant_location_override(
    emp_id: str,
    body: LocationOverrideRequest,
    current_user=Depends(get_current_user)
):
    if current_user["role"] not in ("dealer", "admin", "superadmin"):
        raise HTTPException(403, "Only dealers or admins can grant location overrides")

    if not await employee_exists(emp_id):
        raise HTTPException(404, f"Employee {emp_id} not found")

    from datetime import datetime
    valid_until = None
    if body.valid_until:
        try:
            valid_until = datetime.fromisoformat(body.valid_until)
        except ValueError:
            raise HTTPException(400, "Invalid valid_until format. Use ISO datetime (e.g. 2026-06-10T18:00:00)")

    override = await create_location_override(
        employee_id=emp_id,
        dealer_id=current_user["id"],
        override_lat=body.override_latitude,
        override_lon=body.override_longitude,
        reason=body.reason,
        approved_by=current_user["username"],
        valid_until=valid_until
    )
    return {"status": "success", "override": override}


@router.delete("/employees/location-override/{override_id}")
async def remove_location_override(
    override_id: str,
    current_user=Depends(get_current_user)
):
    if current_user["role"] not in ("dealer", "admin", "superadmin"):
        raise HTTPException(403, "Only dealers or admins can revoke location overrides")

    revoked = await revoke_location_override(override_id)
    if not revoked:
        raise HTTPException(404, f"Override {override_id} not found or already inactive")
    return {"status": "success", "revoked_override_id": override_id}


@router.get("/employees/location-overrides/active")
async def list_active_overrides(current_user=Depends(get_current_user)):
    if current_user["role"] not in ("dealer", "admin", "superadmin"):
        raise HTTPException(403, "Access denied")

    overrides = await get_active_overrides(current_user["id"])
    return {"status": "success", "overrides": overrides}


# ─────────────────────────────────────────────────────────────
# 🔍 ADMIN ROUTES
# ─────────────────────────────────────────────────────────────

@router.get("/admin/search/{lms_id}")
async def search_employee(lms_id: str, _=Depends(require_role("super"))):
    status = await get_employee_status(lms_id)
    if not status.get("exists"):
        raise HTTPException(404, f"No employee found with LMS ID {lms_id}")
    return status


@router.get("/admin/stats")
async def get_stats(_=Depends(require_role("super"))):
    from ..services.attendance import fetch_logs

    employees = await list_employees()
    logs = await fetch_logs()
    logged_ids = {log["employee_id"] for log in logs} if logs else set()

    return {
        "total_employees":          len(employees),
        "total_logs":               len(logs),
        "employees_verified_today": len(logged_ids),
    }