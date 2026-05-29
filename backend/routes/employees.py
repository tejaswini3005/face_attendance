# ---------------------------------------------------------------------------
# IMPORTS
# ---------------------------------------------------------------------------

from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import numpy as np
import cv2
import uuid
import time
from typing import List
import base64

# UPDATED IMPORTS
from ..auth import (
    get_current_user,
    require_role,
    require_permission
)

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
    verify_employee_face,
    log_attendance
)

from ..config import settings
from ..utils.alignment import crop_face_with_landmarks_with_origin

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

        print(
            f"[ERROR:{debug_id}] "
            f"No face detected in image."
        )

        raise HTTPException(
            400,
            "No face detected in image"
        )

    bbox = detection["bbox"]

    x1, y1, x2, y2 = map(int, bbox)

    kpts_abs = _get_robust_landmarks(
        img,
        bbox,
        detection.get("keypoints_5"),
        debug_id
    )

    # Liveness check
    if check_liveness:

        is_real, spoof_details = verify_real_face(
            img,
            bbox,
            debug_id=debug_id
        )

        if not is_real:

            reason = spoof_details.get(
                'reason',
                'Spoof detected'
            )

            print(
                f"[REJECT:{debug_id}] "
                f"Liveness failed: {reason}"
            )

            raise HTTPException(
                400,
                f"Liveness check failed: {reason}"
            )

        else:

            print(
                f"[LIVENESS:{debug_id}] Passed"
            )

    if kpts_abs.ndim == 1:
        kpts_abs = kpts_abs.reshape(5, -1)

    kpts_abs = kpts_abs[:, :2]

    h, w = img.shape[:2]

    face_crop = img[
        max(0, y1):min(h, y2),
        max(0, x1):min(w, x2)
    ]

    crop_origin = np.array(
        [max(0, x1), max(0, y1)],
        dtype=np.float32
    )

    if face_crop.size == 0:

        raise HTTPException(
            400,
            "Invalid face boundaries calculated."
        )

    try:

        face_crop_candidate, origin_candidate = (
            crop_face_with_landmarks_with_origin(
                img,
                {
                    "left_eye": kpts_abs[0],
                    "right_eye": kpts_abs[1],
                    "nose": kpts_abs[2],
                    "mouth_left": kpts_abs[3],
                    "mouth_right": kpts_abs[4],
                },
                out_size=224,
            )
        )

        if (
            face_crop_candidate is not None
            and face_crop_candidate.size > 0
        ):

            face_crop = face_crop_candidate

            crop_origin = np.array(
                origin_candidate,
                dtype=np.float32
            )

    except Exception as e:

        print(
            f"[DEBUG:{debug_id}] "
            f"Landmark crop fallback failed: {e}"
        )

    keypoints_rel = kpts_abs - crop_origin

    return recognizer.get_embedding(
        face_crop,
        keypoints_rel,
        debug_id=debug_id
    )


def _decode_image(contents: bytes) -> np.ndarray:

    nparr = np.frombuffer(
        contents,
        np.uint8
    )

    img = cv2.imdecode(
        nparr,
        cv2.IMREAD_COLOR
    )

    if img is None:

        raise HTTPException(
            400,
            "Invalid or corrupt image file"
        )

    return img


# ---------------------------------------------------------------------------
# POST /register
# Requires can_add_employee permission
# ---------------------------------------------------------------------------

@router.post("/register")
async def register(

    employee_id: str = Form(...),
    name: str = Form(...),
    files: List[UploadFile] = File(...),

    current_user: dict = Depends(
        require_permission("can_add_employee")
    )
):

    debug_id = (
        str(uuid.uuid4())[:8]
        if settings.DEBUG
        else None
    )

    t0 = time.perf_counter()

    employee_id = employee_id.strip()

    if (
        not employee_id.isdigit()
        or len(employee_id) != 6
    ):

        raise HTTPException(
            400,
            "LMS ID must be exactly 6 digits"
        )

    name = name.strip()

    if len(name.split()) < 2:

        raise HTTPException(
            400,
            "Please enter full name"
        )

    if await employee_exists(employee_id):

        raise HTTPException(
            400,
            f"Employee with ID {employee_id} already exists"
        )

    embeddings = []

    for idx, file in enumerate(files):

        try:

            img = _decode_image(
                await file.read()
            )

            emb = _extract_embedding(
                img,
                debug_id=f"{debug_id}_{idx}",
                check_liveness=True
            )

            embeddings.append(emb)

        except HTTPException as e:

            print(
                f"[REGISTER:{debug_id}] "
                f"Image failed: {e.detail}"
            )

    if not embeddings:

        raise HTTPException(
            400,
            "No valid live faces found"
        )

    summed = np.sum(
        embeddings,
        axis=0
    )

    final_embedding = (
        summed / np.linalg.norm(summed)
    ).tolist()

    existing = await find_employee_by_embedding(
        final_embedding
    )

    if existing:

        raise HTTPException(
            400,
            f"Face already belongs to "
            f"{existing['name']} "
            f"({existing['employee_id']})"
        )

    await register_employee(
        employee_id,
        name,
        final_embedding,
        current_user["id"]
    )

    elapsed = round(
        (time.perf_counter() - t0) * 1000
    )

    return {
        "status": "success",
        "message": f"Successfully registered {name}",
        "employee_id": employee_id,
        "photos_used": len(embeddings),
        "elapsed_ms": elapsed
    }


# ---------------------------------------------------------------------------
# GET /employees
# ---------------------------------------------------------------------------

@router.get("/employees")
async def get_all_employees(
    user=Depends(get_current_user)
):
    return await list_employees()


# ---------------------------------------------------------------------------
# GET /employees/{emp_id}
# ---------------------------------------------------------------------------

@router.get("/employees/{emp_id}")
async def get_employee(
    emp_id: str,
    user=Depends(get_current_user)
):

    status = await get_employee_status(emp_id)

    if not status.get("exists"):

        raise HTTPException(
            404,
            f"Employee {emp_id} not found"
        )

    return status


# ---------------------------------------------------------------------------
# DELETE /employees/{emp_id}
# Requires can_delete_employee permission
# ---------------------------------------------------------------------------

@router.delete("/employees/{emp_id}")
async def remove_employee(
    emp_id: str,
    _=Depends(
        require_permission(
            "can_delete_employee"
        )
    )
):

    success = await delete_employee(emp_id)

    if not success:

        raise HTTPException(
            404,
            f"Employee {emp_id} not found"
        )

    return {
        "message":
            f"Employee {emp_id} deleted successfully"
    }


# ---------------------------------------------------------------------------
# PUT /employees/{emp_id}/name
# Requires can_add_employee permission
# ---------------------------------------------------------------------------

@router.put("/employees/{emp_id}/name")
async def update_name(

    emp_id: str,

    name: str = Form(...),

    _=Depends(
        require_permission(
            "can_add_employee"
        )
    ),
):

    name = name.strip()

    if len(name.split()) < 2:

        raise HTTPException(
            400,
            "Please enter full name"
        )

    success = await update_employee_name(
        emp_id,
        name
    )

    if not success:

        raise HTTPException(
            404,
            f"Employee {emp_id} not found"
        )

    return {
        "message":
            f"Name updated to '{name}' "
            f"for employee {emp_id}"
    }


# ---------------------------------------------------------------------------
# PUT /employees/{emp_id}/face
# Requires can_add_employee permission
# ---------------------------------------------------------------------------

@router.put("/employees/{emp_id}/face")
async def update_face(

    emp_id: str,

    files: List[UploadFile] = File(...),

    _=Depends(
        require_permission(
            "can_add_employee"
        )
    ),
):

    debug_id = str(uuid.uuid4())[:8]

    print(
        f"\n[UPDATE FACE:{debug_id}] "
        f"Updating face for {emp_id}"
    )

    if not await employee_exists(emp_id):

        raise HTTPException(
            404,
            f"Employee {emp_id} not found"
        )

    embeddings_list = []

    failed = 0

    for idx, file in enumerate(files):

        try:

            img = _decode_image(
                await file.read()
            )

            emb = _extract_embedding(
                img,
                debug_id=f"{debug_id}_{idx}",
                check_liveness=True
            )

            embeddings_list.append(emb)

        except HTTPException as e:

            print(
                f"[UPDATE FACE:{debug_id}] "
                f"Image failed: {e.detail}"
            )

            failed += 1

    if not embeddings_list:

        raise HTTPException(
            400,
            f"No valid live faces found "
            f"in {failed} image(s)"
        )

    summed = np.sum(
        embeddings_list,
        axis=0
    )

    robust_embedding = (
        summed / np.linalg.norm(summed)
    ).tolist()

    existing_employee = (
        await find_employee_by_embedding(
            robust_embedding
        )
    )

    if (
        existing_employee
        and existing_employee["employee_id"] != emp_id
    ):

        raise HTTPException(
            400,
            f"Cannot update face. "
            f"Face belongs to "
            f"{existing_employee['name']}."
        )

    success = await update_employee_embedding(
        emp_id,
        robust_embedding
    )

    if not success:

        raise HTTPException(
            500,
            "Database update failed"
        )

    return {
        "message":
            f"Face updated for employee {emp_id}",
        "photos_used":
            len(embeddings_list),
        "photos_failed":
            failed,
    }


# ---------------------------------------------------------------------------
# GET /admin/search/{lms_id}
# Still SUPER ONLY
# ---------------------------------------------------------------------------

@router.get("/admin/search/{lms_id}")
async def search_employee(
    lms_id: str,
    _=Depends(require_role("super"))
):

    status = await get_employee_status(lms_id)

    if not status.get("exists"):

        raise HTTPException(
            404,
            f"No employee found with LMS ID {lms_id}"
        )

    return status


# ---------------------------------------------------------------------------
# GET /admin/stats
# Still SUPER ONLY
# ---------------------------------------------------------------------------

@router.get("/admin/stats")
async def get_stats(
    _=Depends(require_role("super"))
):

    from ..services.attendance import fetch_logs

    employees = await list_employees()

    logs = await fetch_logs()

    logged_ids = (
        {log["employee_id"] for log in logs}
        if logs else set()
    )

    return {

        "total_employees":
            len(employees),

        "total_logs":
            len(logs),

        "employees_verified_today":
            len(logged_ids),
    }