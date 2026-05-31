from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Depends
from pydantic import BaseModel
import base64
import numpy as np
import cv2
import uuid
import time
from typing import Optional, List

from ..auth import require_permission, get_current_user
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
    create_manual_log,
    update_log_status,
    delete_log,
)
from ..services.vector_db import vector_db
from ..auth import require_permission
from fastapi.responses import StreamingResponse
import io
import pandas as pd
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter

router = APIRouter()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class VerifyRequest(BaseModel):
    employee_id: Optional[str] = None
    image: Optional[str] = None         # Single base64 image (backward compat)
    images: Optional[List[str]] = None  # Multiple base64 images (3 recommended)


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
    if brightness < 30:
        print(f"[QUALITY:{debug_id}] Too dark (brightness={brightness:.0f})")
        return False, "Image too dark. Please ensure adequate lighting."
    if brightness > 230:
        print(f"[QUALITY:{debug_id}] Too bright (brightness={brightness:.0f})")
        return False, "Image too bright. Please adjust lighting."

    sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
    if sharpness < 10:
        print(f"[QUALITY:{debug_id}] Too blurry (sharpness={sharpness:.1f})")
        return False, "Image too blurry. Please hold still and try again."

    print(f"[QUALITY:{debug_id}] OK (brightness={brightness:.0f}, sharpness={sharpness:.1f})")
    return True, None


def _decode_base64_image(b64_data: str) -> np.ndarray:
    """Decode base64 image string to numpy array."""
    b64 = b64_data.split(',')[1] if ',' in b64_data else b64_data
    image_bytes = base64.b64decode(b64)
    nparr = np.frombuffer(image_bytes, np.uint8)
    return cv2.imdecode(nparr, cv2.IMREAD_COLOR)


def _decode_upload(contents: bytes, debug_id="") -> np.ndarray:
    """Decode raw uploaded bytes into a numpy BGR image."""
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        print(f"[DECODE:{debug_id}] cv2.imdecode returned None")
    return img


def _extract_embedding_single(img: np.ndarray, debug_id: str = "NO_ID") -> tuple:
    """
    Full pipeline: detect → liveness → align → embed.
    Returns (embedding, sharpness_score, success, error_msg).
    """
    try:
        detection = detector.detect(img, debug_id=debug_id)
        if not detection:
            return None, 0.0, False, "No face detected in this image"

        bbox = detection["bbox"]
        x1, y1, x2, y2 = map(int, bbox)
        h, w_img = img.shape[:2]

        face_crop = img[max(0, y1):min(h, y2), max(0, x1):min(w_img, x2)]
        if face_crop.size == 0:
            return None, 0.0, False, "Face crop failed"

        sharpness = cv2.Laplacian(cv2.cvtColor(face_crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()

        kpts_abs = _get_robust_landmarks(img, bbox, detection.get("keypoints_5"), debug_id)

        # Liveness check
        is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
        if not is_real:
            return None, 0.0, False, f"Liveness check failed: {spoof_details.get('reason', 'Unknown')}"

        crop_origin = np.array([max(0, x1), max(0, y1)], dtype=np.float32)
        keypoints_rel = kpts_abs - crop_origin
        embedding = recognizer.get_embedding(face_crop, keypoints_rel, debug_id=debug_id)
        return embedding, float(sharpness), True, None

    except Exception as e:
        return None, 0.0, False, str(e)


# ---------------------------------------------------------------------------
# Route 1 — JSON / base64  (main branch)
# POST /verify
# Body: { employee_id?, image?, images? }
# ---------------------------------------------------------------------------

@router.post("/verify")
async def verify(request: VerifyRequest, req: Request = None):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8] if settings.DEBUG else "dbg"
    print(f"\n[VERIFY:{debug_id}] ── START ──────────────────────────────")

    # Collect images to process
    images_to_process = []
    if request.images and len(request.images) > 0:
        print(f"[VERIFY:{debug_id}] Multi-image mode ({len(request.images)} images)")
        if len(request.images) < 2:
            raise HTTPException(400, detail={
                "code": "INSUFFICIENT_IMAGES",
                "message": "Please provide at least 2 images for multi-image verification."
            })
        images_to_process = request.images[:5]
    elif request.image:
        print(f"[VERIFY:{debug_id}] Single image mode")
        images_to_process = [request.image]
    else:
        raise HTTPException(400, detail={
            "code": "NO_IMAGE",
            "message": "Please provide 'image' (single base64) or 'images' (list of base64)."
        })

    # ── 1. Decode + extract embeddings ────────────────────────────────────
    embeddings = []  # List of (embedding, sharpness)
    for idx, b64_img in enumerate(images_to_process):
        sub_id = f"{debug_id}_img{idx + 1}"
        try:
            img = _decode_base64_image(b64_img)
            if img is None:
                print(f"[{sub_id}] Decode failed"); continue

            h, w = img.shape[:2]
            if h < 100 or w < 100:
                print(f"[{sub_id}] Too small ({w}x{h})"); continue

            quality_ok, quality_msg = _check_image_quality(img, sub_id)
            if not quality_ok:
                print(f"[{sub_id}] Quality failed: {quality_msg}"); continue

            embedding, sharpness, success, error_msg = _extract_embedding_single(img, sub_id)
            if success and embedding is not None:
                embeddings.append((embedding, sharpness))
                print(f"[{sub_id}] ✅ Embedding extracted (sharpness={sharpness:.1f})")
            else:
                print(f"[{sub_id}] ❌ {error_msg}")
        except Exception as e:
            print(f"[{sub_id}] Exception: {e}")

    if not embeddings:
        raise HTTPException(400, detail={
            "code": "NO_VALID_FACES",
            "message": f"No valid faces found in {len(images_to_process)} image(s). Please try again."
        })

    print(f"[VERIFY:{debug_id}] Extracted {len(embeddings)} embedding(s)")

    # ── 2. Sharpness-weighted embedding aggregation ────────────────────────
    emb_array = np.array([e for e, _ in embeddings], dtype=np.float32)
    weights = np.array([s for _, s in embeddings], dtype=np.float32)
    weights = np.clip(weights, 1.0, None)          # avoid zero weights
    weights = weights / weights.sum()
    final_embedding = np.average(emb_array, axis=0, weights=weights)
    final_embedding = final_embedding / (np.linalg.norm(final_embedding) + 1e-8)

    # ── 3. Threshold ────────────────────────────────────────────────────────
    match_threshold = settings.MATCH_THRESHOLD
    print(f"[VERIFY:{debug_id}] Threshold={match_threshold:.2f}")

    # ── 4. 1:1 or 1:N ─────────────────────────────────────────────────────
    if request.employee_id:
        print(f"[VERIFY:{debug_id}] 1:1 for ID={request.employee_id}")
        employee = await verify_employee_face(
            request.employee_id, final_embedding, threshold=match_threshold
        )
        if not employee or not employee.get("verified"):
            # Fallback: Try with horizontally flipped images
            print(f"[VERIFY:{debug_id}] Match failed. Trying with horizontally flipped images (mirror fallback)...")
            flipped_embeddings = []
            for idx, b64_img in enumerate(images_to_process):
                sub_id = f"{debug_id}_flipped_img{idx + 1}"
                try:
                    img_data = _decode_base64_image(b64_img)
                    if img_data is not None:
                        img_flipped = cv2.flip(img_data, 1)
                        emb, sharpness, success, error_msg = _extract_embedding_single(img_flipped, sub_id)
                        if success and emb is not None:
                            flipped_embeddings.append((emb, sharpness))
                except Exception as e:
                    print(f"[{sub_id}] Mirror extract failed: {e}")
            if flipped_embeddings:
                flipped_emb_array = np.array([e for e, _ in flipped_embeddings], dtype=np.float32)
                flipped_weights = np.array([s for _, s in flipped_embeddings], dtype=np.float32)
                flipped_weights = np.clip(flipped_weights, 1.0, None)
                flipped_weights = flipped_weights / flipped_weights.sum()
                final_flipped = np.average(flipped_emb_array, axis=0, weights=flipped_weights)
                final_flipped = final_flipped / (np.linalg.norm(final_flipped) + 1e-8)
                employee_flipped = await verify_employee_face(
                    request.employee_id, final_flipped, threshold=match_threshold
                )
                if employee_flipped and employee_flipped.get("verified"):
                    employee = employee_flipped
                    print(f"[VERIFY:{debug_id}] Mirror-image fallback matched successfully! Similarity={employee.get('similarity', 0.0):.4f}")
    else:
        print(f"[VERIFY:{debug_id}] 1:N search")
        employee = await identify_employee_face(final_embedding, threshold=match_threshold)
        if not employee or not employee.get("verified"):
            # Fallback: Try with horizontally flipped images
            print(f"[VERIFY:{debug_id}] 1:N Match failed. Trying with horizontally flipped images (mirror fallback)...")
            flipped_embeddings = []
            for idx, b64_img in enumerate(images_to_process):
                sub_id = f"{debug_id}_flipped_img{idx + 1}"
                try:
                    img_data = _decode_base64_image(b64_img)
                    if img_data is not None:
                        img_flipped = cv2.flip(img_data, 1)
                        emb, sharpness, success, error_msg = _extract_embedding_single(img_flipped, sub_id)
                        if success and emb is not None:
                            flipped_embeddings.append((emb, sharpness))
                except Exception as e:
                    print(f"[{sub_id}] Mirror extract failed: {e}")
            if flipped_embeddings:
                flipped_emb_array = np.array([e for e, _ in flipped_embeddings], dtype=np.float32)
                flipped_weights = np.array([s for _, s in flipped_embeddings], dtype=np.float32)
                flipped_weights = np.clip(flipped_weights, 1.0, None)
                flipped_weights = flipped_weights / flipped_weights.sum()
                final_flipped = np.average(flipped_emb_array, axis=0, weights=flipped_weights)
                final_flipped = final_flipped / (np.linalg.norm(final_flipped) + 1e-8)
                employee_flipped = await identify_employee_face(final_flipped, threshold=match_threshold)
                if employee_flipped and employee_flipped.get("verified"):
                    employee = employee_flipped
                    print(f"[VERIFY:{debug_id}] Mirror-image fallback matched successfully!")

    if not employee or not employee.get("verified"):
        raise HTTPException(404, detail={
            "code": "FACE_NOT_RECOGNIZED",
            "message": "Face does not match any registered employee or falls below similarity threshold.",
        })

    # ── 5. Log attendance ──────────────────────────────────────────────────
    await log_attendance(employee["employee_id"])

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[VERIFY:{debug_id}] ✅ {employee['employee_id']} ({employee['name']}) "
          f"sim={employee.get('similarity', 0.0):.4f} in {elapsed}ms")

    return {
        "status":           "success",
        "employee_id":      employee["employee_id"],
        "name":             employee["name"],
        "similarity":       round(employee.get("similarity", 0.0), 4),
        "distance":         round(employee.get("distance", 0.0), 4),
        "processing_ms":    elapsed,
        "images_processed": len(embeddings),
    }


# ---------------------------------------------------------------------------
# Route 2 — Auto vector search, no ID needed  (from frontend branch)
# POST /auto-search
# Body: FormData { file }
# ---------------------------------------------------------------------------

@router.post("/auto-search")
async def auto_search_attendance(file: UploadFile = File(...)):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8]
    print(f"\n[AUTO-SEARCH:{debug_id}] ── START ──")

    contents = await file.read()
    img = _decode_upload(contents, debug_id)
    if img is None:
        raise HTTPException(400, detail={"code": "DECODE_FAILED", "message": "Could not decode uploaded image."})

    h, w = img.shape[:2]
    if h < 100 or w < 100:
        raise HTTPException(400, detail={
            "code": "IMAGE_TOO_SMALL",
            "message": f"Image too small ({w}x{h}). Minimum 100x100."
        })

    quality_ok, quality_msg = _check_image_quality(img, debug_id)
    if not quality_ok:
        raise HTTPException(400, detail={"code": "QUALITY_FAILED", "message": quality_msg})

    embedding, sharpness, success, error_msg = _extract_embedding_single(img, debug_id)
    if not success or embedding is None:
        raise HTTPException(400, detail={"code": "NO_FACE", "message": error_msg})

    embedding = embedding / (np.linalg.norm(embedding) + 1e-8)

    result = await vector_db.search(embedding, threshold=settings.MATCH_THRESHOLD)
    if result is None:
        # Fallback: Try with horizontally flipped image
        print(f"[AUTO-SEARCH:{debug_id}] Match failed. Trying with horizontally flipped image (mirror fallback)...")
        try:
            img_flipped = cv2.flip(img, 1)
            flipped_emb, flipped_sharpness, success, error_msg = _extract_embedding_single(img_flipped, debug_id)
            if success and flipped_emb is not None:
                flipped_emb = flipped_emb / (np.linalg.norm(flipped_emb) + 1e-8)
                result_flipped = await vector_db.search(flipped_emb, threshold=settings.MATCH_THRESHOLD)
                if result_flipped is not None:
                    result = result_flipped
                    print(f"[AUTO-SEARCH:{debug_id}] Mirror-image fallback matched successfully! Similarity={result.get('score', 0.0):.4f}")
        except Exception as e:
            print(f"[AUTO-SEARCH:{debug_id}] Mirror-image fallback failed: {e}")

    if result is None:
        raise HTTPException(404, detail={
            "code": "NO_MATCH",
            "message": f"No matching employee found. Similarity below required threshold ({settings.MATCH_THRESHOLD * 100:.0f}%)."
        })

    await log_attendance(result["employee_id"])

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[AUTO-SEARCH:{debug_id}] ✅ {result['employee_id']} ({result['name']}) "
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
async def get_attendance_logs(current_user: dict = Depends(get_current_user)):
    dealer_id = None if current_user.get("role") == "super" else current_user.get("id")
    return await fetch_logs(dealer_id=dealer_id)


@router.get("/logs/{employee_id}")
async def get_employee_logs(
    employee_id: str,
    current_user: dict = Depends(get_current_user)
):
    dealer_id = None if current_user.get("role") == "super" else current_user.get("id")
    logs = await fetch_logs_for_employee(employee_id, dealer_id=dealer_id)
    if logs is None:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"No logs found for employee {employee_id}"
        })
    return logs

# ── Manual Log Modification Routes ──────────────────────────────────────────

class ManualLogRequest(BaseModel):
    employee_id: str
    status: str

@router.post("/logs")
async def manual_log(
    request: ManualLogRequest,
    _ = Depends(require_permission("can_modify_attendance"))
):
    try:
        return await create_manual_log(request.employee_id.strip(), request.status.strip())
    except ValueError as e:
        raise HTTPException(400, detail={"code": "INVALID_EMPLOYEE", "message": str(e)})
    except Exception as e:
        raise HTTPException(500, detail={"code": "SERVER_ERROR", "message": str(e)})


class UpdateLogRequest(BaseModel):
    status: str

@router.put("/logs/{log_id}")
async def update_log(
    log_id: str,
    request: UpdateLogRequest,
    _ = Depends(require_permission("can_modify_attendance"))
):
    success = await update_log_status(log_id, request.status.strip())
    if not success:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Log with ID {log_id} not found."})
    return {"status": "success", "message": "Log updated successfully."}


@router.delete("/logs/{log_id}")
async def delete_log_route(
    log_id: str,
    _ = Depends(require_permission("can_modify_attendance"))
):
    success = await delete_log(log_id)
    if not success:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Log with ID {log_id} not found."})
    return {"status": "success", "message": "Log deleted successfully."}

@router.get("/export")
async def export_attendance(format: str = "csv", current_user: dict = Depends(get_current_user)):
    dealer_id = None if current_user.get("role") == "super" else current_user.get("id")
    logs = await fetch_logs(dealer_id=dealer_id)
    if not logs:
        raise HTTPException(status_code=404, detail="No attendance logs found")

    df = pd.DataFrame(logs)
    format = format.lower()
    if format not in ("csv", "excel", "xlsx", "pdf"):
        raise HTTPException(status_code=400, detail="Invalid format. Choose csv, excel, or pdf.")

    filename = f"attendance_{int(time.time())}.{format if format != 'excel' else 'xlsx'}"
    buffer = io.BytesIO()
    if format == "csv":
        buffer.write(df.to_csv(index=False).encode())
        media_type = "text/csv"
    elif format in ("excel", "xlsx"):
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Attendance")
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:  # PDF
        # Build a table PDF with ReportLab Platypus for a clean layout
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors

        # Prepare data: header + rows (ensure all values are strings)
        data = [list(df.columns)] + df.astype(str).values.tolist()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        elements = []
        elements.append(Paragraph("<b>Attendance Records</b>", styles["Title"]))
        elements.append(Spacer(1, 12))
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ]))
        elements.append(table)
        doc.build(elements)
        media_type = "application/pdf"
    buffer.seek(0)
    return StreamingResponse(buffer, media_type=media_type, headers={"Content-Disposition": f"attachment; filename={filename}"})
