from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from fastapi.responses import JSONResponse
import numpy as np
import cv2
import uuid
from typing import List

from ..services.detector_yolo import YOLOv12FaceDetector
from ..services.recognizer_cvlface import CVLFaceRecognizer

# --- 1. IMPORT LIVENESS PIPELINE ---
from ..services.antispoof.spoof_pipeline import verify_real_face

from ..services.attendance import (
    register_employee,
    list_employees,
    delete_employee,
    update_employee_name,
    update_employee_embedding,
    get_employee_status,
    employee_exists,
    # --- 2. IMPORT FACE MATCHING CHECKER ---
    find_employee_by_embedding, 
)
from ..config import settings
from ..auth import get_current_user, require_role

router = APIRouter()

detector = YOLOv12FaceDetector()
recognizer = CVLFaceRecognizer()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# --- 3. MODIFIED: Added check_liveness flag ---
def _extract_embedding(img: np.ndarray, debug_id: str | None = None, check_liveness: bool = False):
    """Detect face, optionally check liveness, and return embedding, or raise HTTPException."""
    detection = detector.detect(img, debug_id=debug_id)
    if not detection:
        raise HTTPException(400, "No face detected in image")
        
    bbox = detection["bbox"]
    keypoints_abs = detection["keypoints_5"]
    x1, y1, x2, y2 = map(int, bbox)
    face_crop = img[y1:y2, x1:x2]
    if face_crop.size == 0:
        raise HTTPException(400, "Invalid face crop")
        
    # --- NEW: Run Anti-Spoofing Check at Registration Time ---
    if check_liveness:
        is_real, spoof_results = verify_real_face(face_crop)
        if not is_real:
            # Extract the specific reason (e.g., screen detection or texture fail)
            reason = spoof_results.get("reason", "Spoofing attempt detected")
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
    file: UploadFile = File(...),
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

    img = _decode_image(await file.read())
    
    # --- 4. MODIFIED: Force check_liveness=True to block phone/dummy faces ---
    embedding = _extract_embedding(img, debug_id, check_liveness=True)
    
    # --- 5. NEW: Check if this face is already registered to someone else ---
    existing_employee = await find_employee_by_embedding(embedding)
    if existing_employee:
        ex_id = existing_employee["employee_id"]
        ex_name = existing_employee["name"]
        print(f"[REJECT REGISTRATION] Face already belongs to {ex_name} ({ex_id})")
        raise HTTPException(
            status_code=400,
            detail=f"Registration denied. This face is already registered to {ex_name} (ID: {ex_id})."
        )

    await register_employee(employee_id, name, embedding)

    print(f"[DEBUG REG] Registration successful for {employee_id}")
    return {"message": "Employee registered successfully", "employee_id": employee_id}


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
            # --- 6. MODIFIED: Also protect the update face feature from spoofs ---
            emb = _extract_embedding(img, check_liveness=True)
            embeddings_list.append(emb)
        except HTTPException:
            failed += 1

    if not embeddings_list:
        raise HTTPException(400, f"No valid, live faces found in {failed} uploaded image(s)")

    # Average + L2-normalise for a robust embedding
    summed = np.sum(embeddings_list, axis=0)
    robust_embedding = summed / np.linalg.norm(summed)

    # --- 7. NEW: Ensure the updated face doesn't conflict with another employee ---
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

    # employees with at least one log
    logged_ids = {log["employee_id"] for log in logs} if logs else set()

    return {
        "total_employees": len(employees),
        "total_logs": len(logs),
        "employees_verified_today": len(logged_ids),
    }