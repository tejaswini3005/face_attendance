# ---------------------------------------------------------------------------
# IMPORTS
# ---------------------------------------------------------------------------

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Request
from fastapi.responses import JSONResponse
import numpy as np
import cv2
import uuid
from typing import List
import os

from ..services.model_loader import detector,recognizer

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
)
from ..config import settings
from ..auth import get_current_user, require_role
from ..utils.alignment import get_face_landmarks, crop_face_with_landmarks

router = APIRouter()



# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_robust_landmarks(img, bbox, yolo_kpts, debug_id=""):
    """Fallback chain to ensure landmarks are NEVER NaN."""

    # 1. Try YOLO keypoints if present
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

    # 2. Try MediaPipe fallback
    try:

        from ..utils.alignment import get_face_landmarks

        mp_kpts = get_face_landmarks(img)

        if mp_kpts is not None:

            if isinstance(mp_kpts, dict):

                kpts = np.array([
                    mp_kpts["left_eye"],
                    mp_kpts["right_eye"],
                    mp_kpts["nose"],
                    mp_kpts["mouth_left"],
                    mp_kpts["mouth_right"]
                ], dtype=np.float32)

            else:

                kpts = np.array(mp_kpts, dtype=np.float32)

            if not np.isnan(kpts).any():

                print(
                    f"[RECOVERY:{debug_id}] "
                    f"MediaPipe successfully salvaged landmarks."
                )

                return kpts

    except Exception as e:

        print(
            f"[WARN:{debug_id}] "
            f"MediaPipe fallback failed: {e}"
        )

    # 3. Geometry fallback
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1

    print(
        f"[RECOVERY:{debug_id}] "
        f"Using geometric landmark estimation"
    )

    return np.array([
        [x1 + 0.35 * w, y1 + 0.35 * h],
        [x1 + 0.65 * w, y1 + 0.35 * h],
        [x1 + 0.50 * w, y1 + 0.55 * h],
        [x1 + 0.40 * w, y1 + 0.80 * h],
        [x1 + 0.60 * w, y1 + 0.80 * h]
    ], dtype=np.float32)


def _extract_embedding(
    img: np.ndarray,
    debug_id: str = "NO_ID",
    check_liveness: bool = False
):

    detection = detector.detect(
        img,
        debug_id=debug_id
    )

    if not detection:
        raise HTTPException(400, "No face detected in image")
        
    bbox = detection["bbox"]
    keypoints_abs = detection["keypoints_5"]
    x1, y1, x2, y2 = map(int, bbox)
    face_crop = img[y1:y2, x1:x2]
    if face_crop.size == 0:
        raise HTTPException(400, "Invalid face crop")
        
    if check_liveness:
        # ─── FIXED ─────────────────────────────────────────────────────────
        # Pass the full, uncropped 'img' here. The absolute bounding box coordinates 
        # (bbox) are mapped to the scale of the full frame, NOT the face crop!
        # ───────────────────────────────────────────────────────────────────
        is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
        if not is_real:
            reason = spoof_details.get("reason", "Spoofing attempt detected")
            print(f"[REJECT REGISTRATION] Liveness failed. Reason: {reason}")
            raise HTTPException(400, f"Registration rejected: {reason}")

    keypoints_rel = keypoints_abs - np.array([[x1, y1]])
    return recognizer.get_embedding(face_crop, keypoints_rel, debug_id=debug_id)


def _decode_image(contents: bytes) -> np.ndarray:
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Invalid or corrupt image file")
    return img


# ---------------------------------------------------------------------------
# POST /register  — register a new employee with a single photo
# ---------------------------------------------------------------------------

@router.post("/register")
async def register(
    employee_id: str = Form(...),
    name: str = Form(...),
    files: List[UploadFile] = File(...),   # changed: plural 'files'
    user=Depends(get_current_user),
):
    employee_id = employee_id.strip()
    if not employee_id.isdigit() or len(employee_id) != 6:
        raise HTTPException(400, "LMS ID must be exactly 6 digits")

    name = name.strip()
    if len(name.split()) < 2:
        raise HTTPException(400, "Please enter full name (first name and last name)")

    debug_id = str(uuid.uuid4())[:8] if settings.DEBUG else None
    print(f"\n[DEBUG REG] Registering {employee_id} - {name}")

    if await employee_exists(employee_id):
        raise HTTPException(400, f"Employee with ID {employee_id} already exists")

    # Extract embeddings from all uploaded images and average them
    embeddings_list = []
    failed = 0
    for file in files:
        try:
            img = _decode_image(await file.read())
            emb = _extract_embedding(img, debug_id, check_liveness=False)
            embeddings_list.append(emb)
        except HTTPException:
            failed += 1

    if not embeddings_list:
        raise HTTPException(400, f"No valid, live faces found in {failed} uploaded image(s)")

    # Average embeddings for a more robust registration
    summed = np.sum(embeddings_list, axis=0)
    embedding = (summed / np.linalg.norm(summed)).tolist()

    existing_employee = await find_employee_by_embedding(embedding)
    if existing_employee:
        ex_id = existing_employee["employee_id"]
        ex_name = existing_employee["name"]
        raise HTTPException(
            400,
            f"Registration denied. This face is already registered to {ex_name} (ID: {ex_id})."
        )

    await register_employee(employee_id, name, embedding)
    print(f"[DEBUG REG] Registration successful for {employee_id}")
    return {
        "message": "Employee registered successfully",
        "employee_id": employee_id,
        "photos_used": len(embeddings_list),
    }

# ---------------------------------------------------------------------------
# GET /employees  — list all employees (any authenticated user)
# ---------------------------------------------------------------------------

@router.get("/employees")
async def get_all_employees(user=Depends(get_current_user)):
    return await list_employees()


# ---------------------------------------------------------------------------
# GET /employees/{emp_id}  — single employee details
# ---------------------------------------------------------------------------

@router.get("/employees/{emp_id}")
async def get_employee(emp_id: str, user=Depends(get_current_user)):
    status = await get_employee_status(emp_id)
    if not status.get("exists"):
        raise HTTPException(404, f"Employee {emp_id} not found")
    return status


# ---------------------------------------------------------------------------
# DELETE /employees/{emp_id}  — remove employee (super only)
# ---------------------------------------------------------------------------

@router.delete("/employees/{emp_id}")
async def remove_employee(emp_id: str, _=Depends(require_role("super"))):
    success = await delete_employee(emp_id)
    if not success:
        raise HTTPException(404, f"Employee {emp_id} not found")
    return {"message": f"Employee {emp_id} deleted successfully"}


# ---------------------------------------------------------------------------
# PUT /employees/{emp_id}/name  — rename employee (super only)
# ---------------------------------------------------------------------------

@router.put("/employees/{emp_id}/name")
async def update_name(
    emp_id: str,
    name: str = Form(...),
    _=Depends(require_role("super")),
):
    name = name.strip()
    if len(name.split()) < 2:
        raise HTTPException(400, "Please enter full name (first name and last name)")
    success = await update_employee_name(emp_id, name)
    if not success:
        raise HTTPException(404, f"Employee {emp_id} not found")
    return {"message": f"Name updated to '{name}' for employee {emp_id}"}


# ---------------------------------------------------------------------------
# PUT /employees/{emp_id}/face  — re-enrol face from 1-N photos (super only)
# ---------------------------------------------------------------------------

@router.put("/employees/{emp_id}/face")
async def update_face(
    emp_id: str,
    files: List[UploadFile] = File(...),
    _=Depends(require_role("super")),
):
    if not await employee_exists(emp_id):
        raise HTTPException(404, f"Employee {emp_id} not found")

    embeddings_list = []
    failed = 0

    for file in files:
        try:
            img = _decode_image(await file.read())
            emb = _extract_embedding(img, check_liveness=False)
            embeddings_list.append(emb)
        except HTTPException:
            failed += 1

    if not embeddings_list:
        raise HTTPException(400, f"No valid, live faces found in {failed} uploaded image(s)")

    summed = np.sum(embeddings_list, axis=0)
    robust_embedding = (summed / np.linalg.norm(summed)).tolist()

    existing_employee = await find_employee_by_embedding(robust_embedding)
    if existing_employee and existing_employee["employee_id"] != emp_id:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot update face. This face belongs to another employee: {existing_employee['name']}."
        )

    success = await update_employee_embedding(emp_id, robust_embedding)
    if not success:
        raise HTTPException(500, "Database update failed")

    return {
        "message": f"Face updated for employee {emp_id}",
        "photos_used": len(embeddings_list),
        "photos_failed": failed,
    }


# ---------------------------------------------------------------------------
# GET /admin/search/{lms_id}  — lookup by LMS ID (super only)
# ---------------------------------------------------------------------------

@router.get("/admin/search/{lms_id}")
async def search_employee(lms_id: str, _=Depends(require_role("super"))):
    status = await get_employee_status(lms_id)
    if not status.get("exists"):
        raise HTTPException(404, f"No employee found with LMS ID {lms_id}")
    return status


# ---------------------------------------------------------------------------
# GET /admin/stats  — aggregate stats (super only)
# ---------------------------------------------------------------------------

@router.get("/admin/stats")
async def get_stats(_=Depends(require_role("super"))):
    from ..services.attendance import fetch_logs
    employees = await list_employees()
    logs = await fetch_logs()

    logged_ids = {log["employee_id"] for log in logs} if logs else set()

    return {

        "total_employees":
            len(employees),

        "total_logs":
            len(logs),

        "employees_verified_today":
            len(logged_ids),
    }