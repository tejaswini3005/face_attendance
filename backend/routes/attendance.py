from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
import base64
import numpy as np
import cv2
import uuid
import time
import os
from typing import Optional, List

from ..services.model_loader import detector, recognizer
from ..config import settings
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..utils.alignment import get_face_landmarks, crop_face_with_landmarks, crop_face_with_landmarks_with_origin
from ..services.attendance import (
    verify_employee_face,
    identify_employee_face,
    log_attendance
)

router = APIRouter()

# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class VerifyRequest(BaseModel):
    employee_id: Optional[str] = None
    image: Optional[str] = None       # Single image (backward compatibility)
    images: Optional[List[str]] = None  # Multiple images (3 recommended)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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


def _check_image_quality(img, debug_id=""):
    """Validate image brightness and blur to reject low-quality captures."""
    # Check brightness (too dark or too bright)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    brightness = np.mean(gray)
    if brightness < 40:
        print(f"[QUALITY:{debug_id}] Rejected: Image too dark (brightness={brightness:.0f})")
        return False, "Image too dark. Please ensure adequate lighting."
    if brightness > 220:
        print(f"[QUALITY:{debug_id}] Rejected: Image too bright (brightness={brightness:.0f})")
        return False, "Image too bright. Please adjust lighting."
    
    # Check blur using Laplacian variance (higher = sharper)
    laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
    if laplacian_var < 40:  # Threshold for blur detection
        print(f"[QUALITY:{debug_id}] Rejected: Image too blurry (sharpness={laplacian_var:.1f})")
        return False, "Image too blurry. Please hold still and try again."
    
    print(f"[QUALITY:{debug_id}] Image OK (brightness={brightness:.0f}, sharpness={laplacian_var:.1f})")
    return True, None


def _decode_base64_image(b64_data: str) -> np.ndarray:
    """Decode base64 image string to numpy array."""
    b64 = b64_data.split(',')[1] if ',' in b64_data else b64_data
    image_bytes = base64.b64decode(b64)
    nparr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    return img


def _extract_embedding_single(img: np.ndarray, debug_id: str = "NO_ID") -> tuple:
    """Extract embedding from a single image. Returns (embedding, success, error_msg)."""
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
        
        try:
            face_crop_candidate, origin_candidate = crop_face_with_landmarks_with_origin(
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
            if face_crop_candidate is not None and face_crop_candidate.size > 0:
                face_crop_selected = face_crop_candidate
                crop_origin = np.array(origin_candidate, dtype=np.float32)
        except Exception as e:
            print(f"[DEBUG:{debug_id}] Landmark crop fallback: {e}")
        
        keypoints_rel = kpts_abs - crop_origin
        embedding = recognizer.get_embedding(face_crop_selected, keypoints_rel, debug_id=debug_id)
        
        return embedding, True, None
    except Exception as e:
        return None, False, str(e)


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

# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/verify")
async def verify(request: VerifyRequest, req: Request = None):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8] if settings.DEBUG else None
    print(f"\n[VERIFY:{debug_id}] ── START ──────────────────────────────")

    # Determine if using single or multiple images
    images_to_process = []
    
    if request.images and len(request.images) > 0:
        # Multiple images mode
        print(f"[VERIFY:{debug_id}] Processing {len(request.images)} images")
        if len(request.images) < 2:
            raise HTTPException(400, detail={
                "code": "INSUFFICIENT_IMAGES",
                "message": "Please provide at least 2 images for multi-image verification"
            })
        images_to_process = request.images[:5]  # Cap at 5 images max
    elif request.image:
        # Single image mode (backward compatibility)
        print(f"[VERIFY:{debug_id}] Processing single image fallback")
        images_to_process = [request.image]
    else:
        raise HTTPException(400, detail={
            "code": "NO_IMAGE",
            "message": "Please provide either 'image' (single) or 'images' (multiple)"
        })

    # ── 1. Process all images and extract embeddings ──────────────────────
    embeddings = []
    for idx, b64_img in enumerate(images_to_process):
        sub_debug_id = f"{debug_id}_img{idx+1}"
        try:
            img = _decode_base64_image(b64_img)
            
            if img is None:
                print(f"[{sub_debug_id}] Decode failed")
                continue
            
            h, w = img.shape[:2]
            if h < 100 or w < 100:
                print(f"[{sub_debug_id}] Image too small ({w}x{h})")
                continue
            
            # Quality check
            quality_ok, quality_msg = _check_image_quality(img, sub_debug_id)
            if not quality_ok:
                print(f"[{sub_debug_id}] Quality check failed: {quality_msg}")
                continue
            
            # Extract embedding
            embedding, success, error_msg = _extract_embedding_single(img, sub_debug_id)
            if success and embedding is not None:
                embeddings.append(embedding)
                print(f"[{sub_debug_id}] ✅ Embedding extracted")
            else:
                print(f"[{sub_debug_id}] ❌ Failed: {error_msg}")
        
        except Exception as e:
            print(f"[{sub_debug_id}] Exception: {e}")
            continue
    
    if not embeddings:
        raise HTTPException(400, detail={
            "code": "NO_VALID_FACES",
            "message": f"No valid faces found in {len(images_to_process)} image(s). Please try again."
        })
    
    print(f"[VERIFY:{debug_id}] Successfully extracted {len(embeddings)} embedding(s)")
    
    # ── 2. Average embeddings ──────────────────────────────────────────────
    embeddings_array = np.array(embeddings, dtype=np.float32)
    final_embedding = np.mean(embeddings_array, axis=0)
    final_embedding = final_embedding / (np.linalg.norm(final_embedding) + 1e-8)
    
    if len(embeddings) > 1:
        # Compute consistency score (similarity between embeddings)
        similarities = []
        for emb in embeddings:
            sim = float(np.dot(emb, final_embedding))
            similarities.append(sim)
        mean_similarity = np.mean(similarities)
        print(f"[VERIFY:{debug_id}] Multi-image consistency: {mean_similarity:.4f} "
              f"(from {len(embeddings)} images)")
    
    # ── 3. Verification threshold (slightly stricter for single image) ─────
    match_threshold = settings.MATCH_THRESHOLD
    if len(embeddings) == 1:
        match_threshold += 0.02  # Stricter for single image
        print(f"[VERIFY:{debug_id}] Single image mode: raising threshold to {match_threshold:.2f}")
    else:
        print(f"[VERIFY:{debug_id}] Multi-image mode: using standard threshold {match_threshold:.2f}")
    
    # ── 4. 1:1 or 1:N Verification ─────────────────────────────────────────

    if request.employee_id:

        # 1:1 Verification
        print(
            f"[VERIFY:{debug_id}] "
            f"1:1 Verification for ID "
            f"{request.employee_id}"
        )

        employee = await verify_employee_face(
            request.employee_id,
            final_embedding,
            threshold=match_threshold
        )

    else:

        # 1:N Identification
        print(
            f"[VERIFY:{debug_id}] "
            f"1:N Search across all employees"
        )

        employee = await identify_employee_face(
            final_embedding,
            threshold=match_threshold
        )

    if not employee or not employee.get("verified"):

        raise HTTPException(
            404,
            detail={
                "code": "FACE_NOT_RECOGNIZED",
                "message":
                    "Face does not match any registered "
                    "employee or falls below similarity threshold.",
            }
        )

    elapsed = round(
        (time.perf_counter() - t0) * 1000
    )

    print(
        f"[VERIFY:{debug_id}] ✅ Verified "
        f"{employee['employee_id']} "
        f"({employee['name']}) "
        f"similarity={employee.get('similarity', 0.0):.4f} "
        f"in {elapsed}ms"
    )



    # ── 5. Log ─────────────────────────────────────────────────────────────
    await log_attendance(employee["employee_id"])

    return {
        "status": "success",
        "employee_id": employee["employee_id"],
        "name": employee["name"],
        "similarity": round(employee.get("similarity", 0.0), 4),
        "distance": round(employee.get("distance", 0.0), 4),
        "processing_ms": elapsed,
        "images_processed": len(embeddings),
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