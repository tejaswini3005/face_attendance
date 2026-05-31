from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import base64
import numpy as np
import cv2
import uuid
import time
import io
from typing import Optional, List

from ..auth import require_permission, get_current_user
from ..services.model_loader import detector, recognizer
from ..config import settings
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..utils.alignment import get_face_landmarks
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

try:
    import pandas as pd
    _pandas_available = True
except ImportError:
    _pandas_available = False

router = APIRouter()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class VerifyRequest(BaseModel):
    employee_id: Optional[str] = None
    image: Optional[str] = None
    images: Optional[List[str]] = None

class ManualLogRequest(BaseModel):
    employee_id: str
    status: str

class UpdateLogRequest(BaseModel):
    status: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_robust_landmarks(img, bbox, yolo_kpts, debug_id=""):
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
            ], dtype=np.float32)
            if not np.isnan(kpts).any():
                print(f"[RECOVERY:{debug_id}] MediaPipe landmarks obtained.")
                return kpts
    except Exception as e:
        print(f"[WARN:{debug_id}] MediaPipe unavailable: {e}")

    x1, y1, x2, y2 = bbox
    w, h = x2 - x1, y2 - y1
    return np.array([
        [x1 + 0.35 * w, y1 + 0.35 * h],
        [x1 + 0.65 * w, y1 + 0.35 * h],
        [x1 + 0.50 * w, y1 + 0.55 * h],
        [x1 + 0.40 * w, y1 + 0.80 * h],
        [x1 + 0.60 * w, y1 + 0.80 * h]
    ], dtype=np.float32)


def _check_image_quality(img, debug_id=""):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    brightness = np.mean(gray)
    if brightness < 15:
        print(f"[QUALITY:{debug_id}] Too dark (brightness={brightness:.0f})")
        return False, "Image too dark. Please ensure adequate lighting."
    if brightness > 230:
        print(f"[QUALITY:{debug_id}] Too bright (brightness={brightness:.0f})")
        return False, "Image too bright. Please adjust lighting."
    sharpness = cv2.Laplacian(gray, cv2.CV_64F).var()
    if sharpness < 3:
        print(f"[QUALITY:{debug_id}] Too blurry (sharpness={sharpness:.1f})")
        return False, "Image too blurry. Please hold still and try again."
    print(f"[QUALITY:{debug_id}] OK (brightness={brightness:.0f}, sharpness={sharpness:.1f})")
    return True, None


def _decode_base64_image(b64_data: str) -> np.ndarray:
    b64 = b64_data.split(',')[1] if ',' in b64_data else b64_data
    nparr = np.frombuffer(base64.b64decode(b64), np.uint8)
    return cv2.imdecode(nparr, cv2.IMREAD_COLOR)


def _decode_upload(contents: bytes, debug_id="") -> np.ndarray:
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
    if img is None:
        print(f"[DECODE:{debug_id}] cv2.imdecode returned None")
    return img


def _extract_embedding_single(img: np.ndarray, debug_id: str = "NO_ID") -> tuple:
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

        is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
        if not is_real:
            return None, 0.0, False, f"Liveness check failed: {spoof_details.get('reason', 'Unknown')}"

        crop_origin = np.array([max(0, x1), max(0, y1)], dtype=np.float32)
        keypoints_rel = kpts_abs - crop_origin
        embedding = recognizer.get_embedding(face_crop, keypoints_rel, debug_id=debug_id)
        return embedding, float(sharpness), True, None

    except Exception as e:
        return None, 0.0, False, str(e)


def _weighted_embedding(embeddings_with_sharpness):
    emb_array = np.array([e for e, _ in embeddings_with_sharpness], dtype=np.float32)
    weights = np.clip([s for _, s in embeddings_with_sharpness], 1.0, None)
    weights = weights / weights.sum()
    final = np.average(emb_array, axis=0, weights=weights)
    return final / (np.linalg.norm(final) + 1e-8)


# ---------------------------------------------------------------------------
# POST /verify
# ---------------------------------------------------------------------------

@router.post("/verify")
async def verify(request: VerifyRequest, req: Request = None):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8] if settings.DEBUG else "dbg"
    print(f"\n[VERIFY:{debug_id}] ── START ──────────────────────────────")

    images_to_process = []
    if request.images and len(request.images) > 0:
        if len(request.images) < 2:
            raise HTTPException(400, detail={"code": "INSUFFICIENT_IMAGES", "message": "Please provide at least 2 images."})
        images_to_process = request.images[:5]
    elif request.image:
        images_to_process = [request.image]
    else:
        raise HTTPException(400, detail={"code": "NO_IMAGE", "message": "Please provide 'image' or 'images'."})

    embeddings = []
    for idx, b64_img in enumerate(images_to_process):
        sub_id = f"{debug_id}_img{idx + 1}"
        try:
            img = _decode_base64_image(b64_img)
            if img is None: continue
            h, w = img.shape[:2]
            if h < 100 or w < 100: continue
            quality_ok, quality_msg = _check_image_quality(img, sub_id)
            if not quality_ok: continue
            embedding, sharpness, success, error_msg = _extract_embedding_single(img, sub_id)
            if success and embedding is not None:
                embeddings.append((embedding, sharpness))
                print(f"[{sub_id}] ✅ Embedding extracted (sharpness={sharpness:.1f})")
            else:
                print(f"[{sub_id}] ❌ {error_msg}")
        except Exception as e:
            print(f"[{sub_id}] Exception: {e}")

    if not embeddings:
        raise HTTPException(400, detail={"code": "NO_VALID_FACES", "message": "No valid faces found. Please try again."})

    final_embedding = _weighted_embedding(embeddings)
    match_threshold = settings.MATCH_THRESHOLD

    if request.employee_id:
        employee = await verify_employee_face(request.employee_id, final_embedding, threshold=match_threshold)
    else:
        employee = await identify_employee_face(final_embedding, threshold=match_threshold)

    # Mirror fallback
    if not employee or not employee.get("verified"):
        print(f"[VERIFY:{debug_id}] Trying mirror fallback...")
        flipped = []
        for b64_img in images_to_process:
            try:
                img_data = _decode_base64_image(b64_img)
                if img_data is not None:
                    emb, sharpness, success, _ = _extract_embedding_single(cv2.flip(img_data, 1), debug_id)
                    if success and emb is not None:
                        flipped.append((emb, sharpness))
            except Exception:
                pass
        if flipped:
            flipped_emb = _weighted_embedding(flipped)
            if request.employee_id:
                employee = await verify_employee_face(request.employee_id, flipped_emb, threshold=match_threshold)
            else:
                employee = await identify_employee_face(flipped_emb, threshold=match_threshold)

    if not employee or not employee.get("verified"):
        raise HTTPException(404, detail={"code": "FACE_NOT_RECOGNIZED", "message": "Face not recognized."})

    await log_attendance(employee["employee_id"])
    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[VERIFY:{debug_id}] ✅ {employee['employee_id']} sim={employee.get('similarity', 0.0):.4f} in {elapsed}ms")

    return {
        "status": "success",
        "employee_id": employee["employee_id"],
        "name": employee["name"],
        "similarity": round(employee.get("similarity", 0.0), 4),
        "distance": round(employee.get("distance", 0.0), 4),
        "processing_ms": elapsed,
        "images_processed": len(embeddings),
    }


# ---------------------------------------------------------------------------
# POST /auto-search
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
        raise HTTPException(400, detail={"code": "IMAGE_TOO_SMALL", "message": f"Image too small ({w}x{h})."})

    quality_ok, quality_msg = _check_image_quality(img, debug_id)
    if not quality_ok:
        raise HTTPException(400, detail={"code": "QUALITY_FAILED", "message": quality_msg})

    embedding, sharpness, success, error_msg = _extract_embedding_single(img, debug_id)
    if not success or embedding is None:
        raise HTTPException(400, detail={"code": "NO_FACE", "message": error_msg})

    embedding = embedding / (np.linalg.norm(embedding) + 1e-8)
    employee = await identify_employee_face(embedding, threshold=settings.MATCH_THRESHOLD)

    # Mirror fallback
    if not employee or not employee.get("verified"):
        try:
            flipped_emb, _, success, _ = _extract_embedding_single(cv2.flip(img, 1), debug_id)
            if success and flipped_emb is not None:
                flipped_emb = flipped_emb / (np.linalg.norm(flipped_emb) + 1e-8)
                employee = await identify_employee_face(flipped_emb, threshold=settings.MATCH_THRESHOLD)
        except Exception as e:
            print(f"[AUTO-SEARCH:{debug_id}] Mirror fallback failed: {e}")

    if not employee or not employee.get("verified"):
        raise HTTPException(404, detail={"code": "NO_MATCH", "message": "No matching employee found."})

    await log_attendance(employee["employee_id"])
    elapsed = round((time.perf_counter() - t0) * 1000)
    print(f"[AUTO-SEARCH:{debug_id}] ✅ {employee['employee_id']} sim={employee.get('similarity', 0.0):.4f} in {elapsed}ms")

    return {
        "status": "success",
        "employee_id": employee["employee_id"],
        "employee_name": employee["name"],
        "lms_id": employee["employee_id"],
        "similarity": round(employee.get("similarity", 0.0), 4),
        "message": "Attendance marked via auto face search",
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
async def get_employee_logs(employee_id: str, current_user: dict = Depends(get_current_user)):
    dealer_id = None if current_user.get("role") == "super" else current_user.get("id")
    logs = await fetch_logs_for_employee(employee_id, dealer_id=dealer_id)
    if logs is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"No logs found for employee {employee_id}"})
    return logs


@router.post("/logs")
async def manual_log(request: ManualLogRequest, _ = Depends(require_permission("can_modify_attendance"))):
    try:
        return await create_manual_log(request.employee_id.strip(), request.status.strip())
    except ValueError as e:
        raise HTTPException(400, detail={"code": "INVALID_EMPLOYEE", "message": str(e)})
    except Exception as e:
        raise HTTPException(500, detail={"code": "SERVER_ERROR", "message": str(e)})


@router.put("/logs/{log_id}")
async def update_log(log_id: str, request: UpdateLogRequest, _ = Depends(require_permission("can_modify_attendance"))):
    success = await update_log_status(log_id, request.status.strip())
    if not success:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Log {log_id} not found."})
    return {"status": "success", "message": "Log updated successfully."}


@router.delete("/logs/{log_id}")
async def delete_log_route(log_id: str, _ = Depends(require_permission("can_modify_attendance"))):
    success = await delete_log(log_id)
    if not success:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Log {log_id} not found."})
    return {"status": "success", "message": "Log deleted successfully."}


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

@router.get("/export")
async def export_attendance(format: str = "csv", current_user: dict = Depends(get_current_user)):
    if not _pandas_available:
        raise HTTPException(500, detail="pandas not installed — run: pip install pandas openpyxl reportlab")

    dealer_id = None if current_user.get("role") == "super" else current_user.get("id")
    logs = await fetch_logs(dealer_id=dealer_id)
    if not logs:
        raise HTTPException(404, detail="No attendance logs found")

    df = pd.DataFrame(logs)
    format = format.lower()
    buffer = io.BytesIO()
    filename = f"attendance_{int(time.time())}"

    if format == "csv":
        buffer.write(df.to_csv(index=False).encode())
        media_type = "text/csv"
        filename += ".csv"
    elif format in ("excel", "xlsx"):
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Attendance")
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename += ".xlsx"
    elif format == "pdf":
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        data = [list(df.columns)] + df.astype(str).values.tolist()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        styles = getSampleStyleSheet()
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ]))
        doc.build([Paragraph("<b>Attendance Records</b>", styles["Title"]), Spacer(1, 12), table])
        media_type = "application/pdf"
        filename += ".pdf"
    else:
        raise HTTPException(400, detail="Invalid format. Choose csv, excel, or pdf.")

    buffer.seek(0)
    return StreamingResponse(buffer, media_type=media_type, headers={"Content-Disposition": f"attachment; filename={filename}"})
