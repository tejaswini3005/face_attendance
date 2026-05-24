from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
import base64
import numpy as np
import cv2
import uuid
import time
import os
from ..services.model_loader import detector,recognizer

from ..services.attendance import find_employee_by_embedding, log_attendance
from ..config import settings
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..utils.alignment import get_face_landmarks, crop_face_with_landmarks

router = APIRouter()






class VerifyRequest(BaseModel):
    image: str


def _spoof_error(spoof_details: dict):
    """Build a structured 400 response for spoof detection."""
    label = spoof_details.get("silentface_label", "unknown")
    conf  = spoof_details.get("silentface_conf", 0.0)
    reason = spoof_details.get("reason", "Anti-spoof check failed")
    raise HTTPException(
        status_code=400,
        detail={
            "code": "SPOOF_DETECTED",
            "message": "Liveness check failed — please use a real face in front of the camera.",
            "reason": reason,
            "scores": {
                k: round(v, 4) if isinstance(v, float) else v
                for k, v in spoof_details.items()
            },
        }
    )


@router.post("/verify")
async def verify(request: VerifyRequest, req: Request):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8] if settings.DEBUG else None
    print(f"\n[VERIFY:{debug_id}] ── START ──────────────────────────────")

    # ── 1. Decode ──────────────────────────────────────────────────────────
    try:
        b64 = request.image.split(',')[1] if ',' in request.image else request.image
        image_bytes = base64.b64decode(b64)
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if debug_id:
            os.makedirs("/tmp/face_debug", exist_ok=True)
            raw_path=f"/tmp/face_debug/verify_raw_{debug_id}.jpg"
            cv2.imwrite(raw_path, img)
            print(f"[VERIFY : {debug_id}] Raw image saved to {raw_path}")
            print(f"[VERIFY:{debug_id}] Image min/max pixel: {img.min()}/{img.max()}")

    except Exception as e:
        raise HTTPException(400, detail={"code": "DECODE_ERROR", "message": f"Could not decode image: {e}"})

    if img is None:
        raise HTTPException(400, detail={"code": "DECODE_ERROR", "message": "Invalid or corrupt image data"})

    h, w = img.shape[:2]
    if h < 100 or w < 100:
        raise HTTPException(400, detail={"code": "IMAGE_TOO_SMALL", "message": f"Image too small ({w}x{h}). Minimum 100x100."})

    print(f"[VERIFY:{debug_id}] Image {w}x{h}")

    # ── 2. Face detection ──────────────────────────────────────────────────
    detection = detector.detect(img, debug_id=debug_id)
    if not detection:
        raise HTTPException(400, detail={
            "code": "NO_FACE_DETECTED",
            "message": "No face detected. Please ensure your face is clearly visible and well-lit.",
        })

    bbox = detection['bbox']
    keypoints_abs = detection['keypoints_5']
    x1, y1, x2, y2 = map(int, bbox)
    raw_face_crop = img[y1:y2, x1:x2]

    if raw_face_crop.size == 0:
        raise HTTPException(400, detail={"code": "CROP_ERROR", "message": "Face crop failed. Please try again."})

    face_area = (x2 - x1) * (y2 - y1)
    image_area = h * w
    if face_area / image_area < 0.03:
        raise HTTPException(400, detail={
            "code": "FACE_TOO_SMALL",
            "message": "Face is too far from camera. Please move closer.",
        })

    print(f"[VERIFY:{debug_id}] YOLO bbox={bbox}, score={detection['score']:.3f}, area_ratio={face_area/image_area:.2f}")

    # ── 3. Aligned crop (MediaPipe) ────────────────────────────────────────
    landmarks = get_face_landmarks(img)
    if landmarks is not None:
        _mp_crop = crop_face_with_landmarks(img, landmarks)
        face_crop_spoof = _mp_crop if _mp_crop is not None else raw_face_crop
        print(f"[VERIFY:{debug_id}] MediaPipe crop OK")
    else:
        face_crop_spoof = raw_face_crop
        print(f"[VERIFY:{debug_id}] MediaPipe fallback → YOLO crop")

    # ── 4. Anti-spoof ──────────────────────────────────────────────────────
    # --- FIXED: Passed the required bbox argument to verify_real_face ---
    is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
    if not is_real:
        print(f"[VERIFY:{debug_id}] SPOOF REJECTED: {spoof_details}")
        _spoof_error(spoof_details)

    print(f"[VERIFY:{debug_id}] Liveness OK — final={spoof_details.get('final', '?')}")

    # ── 5. Embedding ───────────────────────────────────────────────────────
    keypoints_rel = keypoints_abs - np.array([[x1, y1]])
    try:
        embedding = recognizer.get_embedding(raw_face_crop, keypoints_rel, debug_id=debug_id)
    except Exception as e:
        raise HTTPException(500, detail={"code": "EMBEDDING_ERROR", "message": f"Feature extraction failed: {e}"})

    # ── 6. Search ──────────────────────────────────────────────────────────
    employee = await find_employee_by_embedding(embedding)
    if not employee:
        raise HTTPException(404, detail={
            "code": "FACE_NOT_RECOGNIZED",
            "message": "Face not recognized. Please register first or try again in better lighting.",
        })

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[VERIFY:{debug_id}] ✅ Matched {employee['employee_id']} ({employee['name']}) "
          f"dist={employee['distance']:.4f} in {elapsed}ms")

    # ── 7. Log ─────────────────────────────────────────────────────────────
    await log_attendance(employee["employee_id"])

    return {
        "status": "success",
        "employee_id": employee["employee_id"],
        "name": employee["name"],
        "distance": round(employee["distance"], 4),
        "processing_ms": elapsed,
    }


@router.get("/logs")
async def get_attendance_logs():
    from ..services.attendance import fetch_logs
    return await fetch_logs()


@router.get("/logs/{employee_id}")
async def get_employee_logs(employee_id: str):
    from ..services.attendance import fetch_logs_for_employee
    logs = await fetch_logs_for_employee(employee_id)
    if logs is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"No logs for {employee_id}"})
    return logs


async def get_employee_status(employee_id: str):
    from sqlalchemy import text
    from ..database import AsyncSessionLocal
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
            "exists": True,
            "verified": log is not None,
            "timestamp": str(log[0]) if log else None,
            "name": emp[0],
            "registered_at": str(emp[1]),
        }