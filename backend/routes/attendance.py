from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form
import numpy as np
import cv2
import uuid
import time
from typing import Optional

from ..services.model_loader import detector, recognizer
from ..config import settings
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..utils.alignment import get_face_landmarks, crop_face_with_landmarks_with_origin
from ..services.attendance import (
    verify_employee_face,
    identify_employee_face,
    log_attendance,
    fetch_logs,
    fetch_logs_for_employee,
)
from ..services.vector_db import vector_db

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_robust_landmarks(img, bbox, yolo_kpts, debug_id=""):
    """Use YOLO keypoints if valid, then MediaPipe, then bbox-based estimation."""

    # 1. Try YOLO keypoints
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

    # 2. MediaPipe fallback
    try:
        mp_kpts = get_face_landmarks(img)
        if mp_kpts is not None:
            kpts = np.array([
                mp_kpts["left_eye"], mp_kpts["right_eye"], mp_kpts["nose"],
                mp_kpts["mouth_left"], mp_kpts["mouth_right"]
            ], dtype=np.float32)
            if not np.isnan(kpts).any():
                print(f"[RECOVERY:{debug_id}] MediaPipe landmarks obtained.")
                return kpts
    except Exception as e:
        print(f"[WARN:{debug_id}] MediaPipe unavailable: {e}")

    # 3. Geometry-based estimation from bbox
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    print(f"[RECOVERY:{debug_id}] Using bbox-proportional landmarks (w={w:.0f}, h={h:.0f})")
    return np.array([
        [x1 + 0.35 * w, y1 + 0.35 * h],
        [x1 + 0.65 * w, y1 + 0.35 * h],
        [x1 + 0.50 * w, y1 + 0.55 * h],
        [x1 + 0.40 * w, y1 + 0.80 * h],
        [x1 + 0.60 * w, y1 + 0.80 * h]
    ], dtype=np.float32)


def _check_image_quality(img, debug_id=""):
    """Reject images that are too dark, too bright, or too blurry."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    brightness = np.mean(gray)
    if brightness < 10:
        print(f"[QUALITY:{debug_id}] Too dark (brightness={brightness:.0f})")
        return False, "Image too dark. Please ensure adequate lighting."
    if brightness > 220:
        print(f"[QUALITY:{debug_id}] Too bright (brightness={brightness:.0f})")
        return False, "Image too bright. Please adjust lighting."

    sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
    if sharpness < 10:
        print(f"[QUALITY:{debug_id}] Too blurry (sharpness={sharpness:.1f})")
        return False, "Image too blurry. Please hold still and try again."

    print(f"[QUALITY:{debug_id}] OK (brightness={brightness:.0f}, sharpness={sharpness:.1f})")
    return True, None


def _decode_upload(contents: bytes, debug_id=""):
    """Decode raw uploaded bytes into a numpy BGR image."""
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        print(f"[DECODE:{debug_id}] cv2.imdecode returned None")
    return img


def _extract_embedding_single(img: np.ndarray, debug_id: str = "NO_ID") -> tuple:
    """
    Full pipeline: detect → liveness → align → embed.
    Returns (embedding, success, error_msg).
    """
    try:
        detection = detector.detect(img, debug_id=debug_id)
        if not detection:
            return None, False, "No face detected in this image"

        bbox = detection["bbox"]
        x1, y1, x2, y2 = map(int, bbox)
        h, w_img = img.shape[:2]

        face_crop = img[max(0, y1):min(h, y2), max(0, x1):min(w_img, x2)]
        if face_crop.size == 0:
            return None, False, "Face crop failed"

        kpts_abs = _get_robust_landmarks(img, bbox, detection.get("keypoints_5"), debug_id)

        # Liveness check
        is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
        if not is_real:
            return None, False, f"Liveness check failed: {spoof_details.get('reason', 'Unknown')}"

        crop_origin = np.array([x1, y1], dtype=np.float32)
        face_crop_selected = face_crop

        keypoints_rel = kpts_abs - crop_origin
        embedding = recognizer.get_embedding(face_crop_selected, keypoints_rel, debug_id=debug_id)
        return embedding, True, None

    except Exception as e:
        return None, False, str(e)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/verify")
async def verify(
    employee_id: str = Form(...),
    file: UploadFile = File(...),
):
    """
    Mode 1 — LMS ID + Face.
    Frontend sends: FormData { employee_id, file (binary JPEG) }
    """
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8]
    print(f"\n[VERIFY:{debug_id}] ── START (employee_id={employee_id}) ──")

    # 1. Decode image
    contents = await file.read()
    img = _decode_upload(contents, debug_id)
    if img is None:
        raise HTTPException(400, detail={
            "code": "DECODE_FAILED",
            "message": "Could not decode uploaded image."
        })

    # 2. Size sanity check
    h, w = img.shape[:2]
    if h < 100 or w < 100:
        raise HTTPException(400, detail={
            "code": "IMAGE_TOO_SMALL",
            "message": f"Image too small ({w}x{h}). Minimum 100x100 required."
        })

    # 3. Quality check
    quality_ok, quality_msg = _check_image_quality(img, debug_id)
    if not quality_ok:
        raise HTTPException(400, detail={"code": "QUALITY_FAILED", "message": quality_msg})

    # 4. Extract embedding
    embedding, success, error_msg = _extract_embedding_single(img, debug_id)
    if not success or embedding is None:
        raise HTTPException(400, detail={"code": "NO_FACE", "message": error_msg})

    # 5. Normalize + apply stricter threshold for single image
    embedding = embedding / (np.linalg.norm(embedding) + 1e-8)
    match_threshold = settings.MATCH_THRESHOLD + 0.02
    print(f"[VERIFY:{debug_id}] Using threshold={match_threshold:.2f}")

    # 6. 1:1 Verification against stored embedding for this employee
    employee = await verify_employee_face(employee_id, embedding, threshold=match_threshold)
    if not employee or not employee.get("verified"):
        raise HTTPException(404, detail={
            "code": "FACE_NOT_RECOGNIZED",
            "message": "Face does not match the provided LMS ID."
        })

    # 7. Log attendance
    await log_attendance(employee["employee_id"])

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[VERIFY:{debug_id}] ✅ {employee['employee_id']} ({employee['name']}) "
          f"sim={employee.get('similarity', 0.0):.4f} in {elapsed}ms")

    return {
        "status":        "success",
        "employee_id":   employee["employee_id"],
        "employee_name": employee["name"],          
        "lms_id":        employee["employee_id"],   
        "similarity":    round(employee.get("similarity", 0.0), 4),
        "message":       "Attendance marked successfully",
        "processing_ms": elapsed,
    }


@router.post("/auto-search")
async def auto_search_attendance(file: UploadFile = File(...)):
    """
    Mode 2 — Auto Vector Search. No LMS ID needed.
    Frontend sends: FormData { file (binary JPEG) }
    Searches all stored embeddings; marks attendance if similarity >= 90%.
    """
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8]
    print(f"\n[AUTO-SEARCH:{debug_id}] ── START ──")

    # 1. Decode image
    contents = await file.read()
    img = _decode_upload(contents, debug_id)
    if img is None:
        raise HTTPException(400, detail={
            "code": "DECODE_FAILED",
            "message": "Could not decode uploaded image."
        })

    # 2. Size sanity check
    h, w = img.shape[:2]
    if h < 100 or w < 100:
        raise HTTPException(400, detail={
            "code": "IMAGE_TOO_SMALL",
            "message": f"Image too small ({w}x{h}). Minimum 100x100 required."
        })

    # 3. Quality check
    quality_ok, quality_msg = _check_image_quality(img, debug_id)
    if not quality_ok:
        raise HTTPException(400, detail={"code": "QUALITY_FAILED", "message": quality_msg})

    # 4. Extract embedding
    embedding, success, error_msg = _extract_embedding_single(img, debug_id)
    if not success or embedding is None:
        raise HTTPException(400, detail={"code": "NO_FACE", "message": error_msg})

    # 5. Normalize
    embedding = embedding / (np.linalg.norm(embedding) + 1e-8)

    # 6. Vector DB search (threshold = 0.90)
    result = await vector_db.search(embedding, threshold=0.90)
    if result is None:
        raise HTTPException(404, detail={
            "code": "NO_MATCH",
            "message": "No matching employee found. Similarity below 90% threshold."
        })

    # 7. Log attendance
    await log_attendance(result["employee_id"])

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[AUTO-SEARCH:{debug_id}] ✅ Matched {result['employee_id']} ({result['name']}) "
          f"sim={result['score']:.4f} in {elapsed}ms")

    return {
        "status":        "success",
        "employee_id":   result["employee_id"],
        "employee_name": result["name"],         
        "lms_id":        result["employee_id"],  
        "similarity":    round(result["score"], 4),
        "message":       "Attendance marked via auto face search",
        "processing_ms": elapsed,
    }


# ---------------------------------------------------------------------------
# Log routes
# ---------------------------------------------------------------------------

@router.get("/logs")
async def get_attendance_logs():
    from ..services.attendance import fetch_logs
    return await fetch_logs()


@router.get("/logs/{employee_id}")
async def get_employee_logs(employee_id: str):
    from ..services.attendance import fetch_logs_for_employee
    logs = await fetch_logs_for_employee(employee_id)
    if logs is None:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"No logs found for employee {employee_id}"
        })
    return logs



@router.get('/spoof-stats')
async def get_spoof_stats():
    from ..database import AsyncSessionLocal
    from sqlalchemy import text
    async with AsyncSessionLocal() as session:
        weekly = await session.execute(text('''
            SELECT DATE(timestamp) as day, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'SPOOF_DETECTED'
            AND timestamp >= NOW() - INTERVAL '7 days'
            GROUP BY DATE(timestamp) ORDER BY day
        '''))
        monthly = await session.execute(text('''
            SELECT TO_CHAR(timestamp, 'YYYY-MM') as month, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'SPOOF_DETECTED'
            AND timestamp >= NOW() - INTERVAL '6 months'
            GROUP BY TO_CHAR(timestamp, 'YYYY-MM') ORDER BY month
        '''))
        total = await session.execute(text('''
            SELECT COUNT(*) FROM verification_logs WHERE failure_reason = 'SPOOF_DETECTED'
        '''))
        success_total = await session.execute(text('''
            SELECT COUNT(*) FROM verification_logs WHERE success = true
        '''))
        weekly_rows = [{'day': str(r[0]), 'attempts': r[1]} for r in weekly.fetchall()]
        monthly_rows = [{'month': r[0], 'attempts': r[1]} for r in monthly.fetchall()]
        total_spoof = total.scalar()
        total_success = success_total.scalar()
        return {
            'weekly': weekly_rows,
            'monthly': monthly_rows,
            'total_spoof_attempts': total_spoof,
            'total_successful': total_success,
            'spoof_rate': round((total_spoof / (total_spoof + total_success) * 100), 1) if (total_spoof + total_success) > 0 else 0
        }



@router.get('/spoof-stats')
async def get_spoof_stats():
    from ..database import AsyncSessionLocal
    from sqlalchemy import text
    async with AsyncSessionLocal() as session:
        weekly = await session.execute(text('''
            SELECT DATE(timestamp) as day, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'SPOOF_DETECTED'
            AND timestamp >= NOW() - INTERVAL '7 days'
            GROUP BY DATE(timestamp) ORDER BY day
        '''))
        monthly = await session.execute(text('''
            SELECT TO_CHAR(timestamp, 'YYYY-MM') as month, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'SPOOF_DETECTED'
            AND timestamp >= NOW() - INTERVAL '6 months'
            GROUP BY TO_CHAR(timestamp, 'YYYY-MM') ORDER BY month
        '''))
        total = await session.execute(text('''
            SELECT COUNT(*) FROM verification_logs WHERE failure_reason = 'SPOOF_DETECTED'
        '''))
        success_total = await session.execute(text('''
            SELECT COUNT(*) FROM verification_logs WHERE success = true
        '''))
        weekly_rows = [{'day': str(r[0]), 'attempts': r[1]} for r in weekly.fetchall()]
        monthly_rows = [{'month': r[0], 'attempts': r[1]} for r in monthly.fetchall()]
        total_spoof = total.scalar()
        total_success = success_total.scalar()
        return {
            'weekly': weekly_rows,
            'monthly': monthly_rows,
            'total_spoof_attempts': total_spoof,
            'total_successful': total_success,
            'spoof_rate': round((total_spoof / (total_spoof + total_success) * 100), 1) if (total_spoof + total_success) > 0 else 0
        }

