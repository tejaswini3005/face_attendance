from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
import base64
import numpy as np
import cv2
import uuid
import time
import os
from ..services.model_loader import detector,recognizer

from ..config import settings
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..utils.alignment import get_face_landmarks, crop_face_with_landmarks
from ..services.attendance import verify_employee_face, log_attendance
router = APIRouter()

def _get_robust_landmarks(img, bbox, yolo_kpts, debug_id=""):
    """Use YOLO keypoints if valid, then MediaPipe, then bbox-based estimation."""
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
            # Validate keypoints are within reasonable bounds relative to bbox
            x1, y1, x2, y2 = bbox
            if np.all(kpts >= [x1, y1]) and np.all(kpts <= [x2, y2]):
                return kpts

    # 2. Try MediaPipe Fallback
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

    # 3. Geometry-based landmark estimation using bbox proportions
    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    print(f"[RECOVERY:{debug_id}] Using bbox-proportional landmarks (w={w:.0f}, h={h:.0f})")
    
    # These proportions are based on typical face geometry relative to detection box
    return np.array([
        [x1 + 0.35 * w, y1 + 0.35 * h],  # Left eye (slightly inward from edge)
        [x1 + 0.65 * w, y1 + 0.35 * h],  # Right eye
        [x1 + 0.50 * w, y1 + 0.55 * h],  # Nose tip (lower center)
        [x1 + 0.40 * w, y1 + 0.80 * h],  # Left mouth corner
        [x1 + 0.60 * w, y1 + 0.80 * h]   # Right mouth corner
    ], dtype=np.float32)






class VerifyRequest(BaseModel):
    employee_id: str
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

    # Adaptive verification threshold for lower-quality inputs.
    match_threshold = max(settings.MATCH_THRESHOLD, 0.78)
    if face_area / image_area < 0.06:
        match_threshold = max(0.70, match_threshold - 0.03)
        print(f"[VERIFY:{debug_id}] Low face area ({face_area/image_area:.2f}), lowering match threshold to {match_threshold:.2f}")

    # If MediaPipe landmarks were unavailable, allow a slightly lower cosine similarity.
    landmarks = get_face_landmarks(img)
    if landmarks is None:
        match_threshold = max(0.70, match_threshold - 0.03)
        print(f"[VERIFY:{debug_id}] No MediaPipe landmarks available, lowering match threshold to {match_threshold:.2f}")

    # ── 3. Aligned crop (MediaPipe) ────────────────────────────────────────
    if landmarks is not None:
        _mp_crop = crop_face_with_landmarks(img, landmarks)
        face_crop_spoof = _mp_crop if _mp_crop is not None else raw_face_crop
        print(f"[VERIFY:{debug_id}] MediaPipe crop OK")
    else:
        face_crop_spoof = raw_face_crop
        print(f"[VERIFY:{debug_id}] MediaPipe fallback → YOLO crop")

    # ── 4. Anti-spoof ──────────────────────────────────────────────────────
    is_real, spoof_details = verify_real_face(img, bbox, face_crop_bgr=face_crop_spoof, debug_id=debug_id)
    if not is_real:
        print(f"[VERIFY:{debug_id}] SPOOF REJECTED: {spoof_details}")
        _spoof_error(spoof_details)

    print(f"[VERIFY:{debug_id}] Liveness OK — final={spoof_details.get('final', '?')}")

    # ── 5. Embedding ───────────────────────────────────────────────────────
    try:
        keypoints_abs_np = _get_robust_landmarks(img, bbox, keypoints_abs, debug_id=debug_id)
        if keypoints_abs_np.shape != (5, 2):
            raise ValueError("Expected 5x2 landmark coordinates")
    except HTTPException:
        raise
    except Exception as e:
        print(f"\n[ERROR KEYPOINTS] Robust landmark extraction failed: {e}")
        raise HTTPException(400, detail={"code": "KEYPOINT_ERROR", "message": f"Invalid facial keypoints format: {e}"})

    keypoints_rel = keypoints_abs_np - np.array([x1, y1], dtype=np.float32)
    
    try:
        embedding = recognizer.get_embedding(raw_face_crop, keypoints_rel, debug_id=debug_id)
    except Exception as e:
        raise HTTPException(500, detail={"code": "EMBEDDING_ERROR", "message": f"Feature extraction failed: {e}"})

    # ── 6. 1:1 Targeted Search ─────────────────────────────────────────────
    # Replaced 1:N search with our optimized 1:1 verification
    employee = await verify_employee_face(request.employee_id, embedding, threshold=match_threshold)
    
    if not employee or not employee.get("verified"):
        raise HTTPException(404, detail={
            "code": "FACE_NOT_RECOGNIZED",
            "message": "Face does not match the provided Employee ID or falls below similarity threshold.",
        })

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[VERIFY:{debug_id}] ✅ Verified {employee['employee_id']} ({employee['name']}) "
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

