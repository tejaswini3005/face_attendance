from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional
import numpy as np
import cv2
import uuid
import time
import csv
import io
from datetime import datetime, timezone

from ..services.model_loader import detector, recognizer
from ..config import settings
from ..services.antispoof.spoof_pipeline import verify_real_face
from ..utils.alignment import get_face_landmarks, crop_face_with_landmarks_with_origin
from ..services.attendance import (
    verify_employee_face,
    identify_employee_face,
    log_attendance,
    log_spoof_attempt,
    fetch_logs,
    fetch_logs_for_employee,
    validate_employee_location,
    create_location_override,
    revoke_location_override,
    get_active_overrides,
    update_log_status,
    delete_log,
    create_manual_log,
    log_verification_success,
)
from ..services.vector_db import vector_db
from ..auth import get_current_user

router = APIRouter()


# ─────────────────────────────────────────────────────────────
# 📦 REQUEST SCHEMAS
# ─────────────────────────────────────────────────────────────

class LocationOverrideRequest(BaseModel):
    employee_id: str
    override_latitude: float
    override_longitude: float
    reason: str
    valid_until: Optional[datetime] = None


class ManualLogRequest(BaseModel):
    employee_id: str
    status: str


class UpdateLogRequest(BaseModel):
    status: str


# ─────────────────────────────────────────────────────────────
# 🛠️ INTERNAL HELPERS
# ─────────────────────────────────────────────────────────────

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

        is_real, spoof_details = verify_real_face(img, bbox, debug_id=debug_id)
        if not is_real:
            return None, False, f"Liveness check failed: {spoof_details.get('reason', 'Unknown')}"

        crop_origin = np.array([x1, y1], dtype=np.float32)
        keypoints_rel = kpts_abs - crop_origin
        embedding = recognizer.get_embedding(face_crop, keypoints_rel, debug_id=debug_id)
        return embedding, True, None

    except Exception as e:
        return None, False, str(e)


def _parse_optional_float(value: Optional[str]) -> Optional[float]:
    """Safely parse an optional float form field."""
    try:
        return float(value) if value not in (None, "", "null", "undefined") else None
    except (ValueError, TypeError):
        return None


# ─────────────────────────────────────────────────────────────
# ✅ MODE 1: LMS ID + FACE VERIFY
# ─────────────────────────────────────────────────────────────

@router.post("/verify")
async def verify(
    employee_id: str = Form(...),
    file: UploadFile = File(...),
    latitude: Optional[str] = Form(None),
    longitude: Optional[str] = Form(None),
):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8]
    print(f"\n[VERIFY:{debug_id}] ── START (employee_id={employee_id}) ──")

    emp_lat = _parse_optional_float(latitude)
    emp_lon = _parse_optional_float(longitude)

    contents = await file.read()
    img = _decode_upload(contents, debug_id)
    if img is None:
        raise HTTPException(400, detail={
            "code": "DECODE_FAILED",
            "message": "Could not decode uploaded image."
        })

    h, w = img.shape[:2]
    if h < 100 or w < 100:
        raise HTTPException(400, detail={
            "code": "IMAGE_TOO_SMALL",
            "message": f"Image too small ({w}x{h}). Minimum 100x100 required."
        })

    quality_ok, quality_msg = _check_image_quality(img, debug_id)
    if not quality_ok:
        raise HTTPException(400, detail={"code": "QUALITY_FAILED", "message": quality_msg})

    embedding, success, error_msg = _extract_embedding_single(img, debug_id)
    if not success or embedding is None:
        if "Liveness check failed" in (error_msg or ""):
            await log_spoof_attempt(
                employee_id=employee_id,
                failure_reason="SPOOF_DETECTED",
                latitude=emp_lat,
                longitude=emp_lon
            )
        raise HTTPException(400, detail={"code": "NO_FACE", "message": error_msg})

    embedding = embedding / (np.linalg.norm(embedding) + 1e-8)
    match_threshold = settings.MATCH_THRESHOLD + 0.02
    print(f"[VERIFY:{debug_id}] Using threshold={match_threshold:.2f}")

    employee = await verify_employee_face(employee_id, embedding, threshold=match_threshold)
    if not employee or not employee.get("verified"):
        raise HTTPException(404, detail={
            "code": "FACE_NOT_RECOGNIZED",
            "message": "Face does not match the provided LMS ID."
        })

    geo_result = {"allowed": True, "distance": None, "overridden": False, "reason": "No GPS provided"}
    if emp_lat is not None and emp_lon is not None:
        geo_result = await validate_employee_location(employee_id, emp_lat, emp_lon)
        if not geo_result["allowed"]:
            await log_spoof_attempt(
                employee_id=employee_id,
                failure_reason="OUT_OF_RANGE",
                latitude=emp_lat,
                longitude=emp_lon
            )
            raise HTTPException(403, detail={
                "code": "OUT_OF_RANGE",
                "message": geo_result["reason"],
                "distance_meters": geo_result["distance"]
            })

    await log_attendance(
        employee_id=employee["employee_id"],
        latitude=emp_lat,
        longitude=emp_lon,
        distance_from_dealer=geo_result.get("distance"),
        location_overridden=geo_result.get("overridden", False)
    )

    await log_verification_success(
        employee_id=employee["employee_id"],
        similarity_score=employee.get("similarity"),
        latitude=emp_lat,
        longitude=emp_lon
    )

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(
        f"[VERIFY:{debug_id}] ✅ {employee['employee_id']} ({employee['name']}) "
        f"sim={employee.get('similarity', 0.0):.4f} dist={geo_result.get('distance')}m "
        f"override={geo_result.get('overridden')} in {elapsed}ms"
    )

    return {
        "status":              "success",
        "employee_id":         employee["employee_id"],
        "employee_name":       employee["name"],
        "lms_id":              employee["employee_id"],
        "similarity":          round(employee.get("similarity", 0.0), 4),
        "message":             "Attendance marked successfully",
        "processing_ms":       elapsed,
        "distance_meters":     geo_result.get("distance"),
        "location_overridden": geo_result.get("overridden", False),
    }


# ─────────────────────────────────────────────────────────────
# 🔍 MODE 2: AUTO FACE SEARCH (No LMS ID)
# ─────────────────────────────────────────────────────────────

@router.post("/auto-search")
async def auto_search_attendance(
    file: UploadFile = File(...),
    latitude: Optional[str] = Form(None),
    longitude: Optional[str] = Form(None),
):
    t0 = time.perf_counter()
    debug_id = str(uuid.uuid4())[:8]
    print(f"\n[AUTO-SEARCH:{debug_id}] ── START ──")

    emp_lat = _parse_optional_float(latitude)
    emp_lon = _parse_optional_float(longitude)

    contents = await file.read()
    img = _decode_upload(contents, debug_id)
    if img is None:
        raise HTTPException(400, detail={
            "code": "DECODE_FAILED",
            "message": "Could not decode uploaded image."
        })

    h, w = img.shape[:2]
    if h < 100 or w < 100:
        raise HTTPException(400, detail={
            "code": "IMAGE_TOO_SMALL",
            "message": f"Image too small ({w}x{h}). Minimum 100x100 required."
        })

    quality_ok, quality_msg = _check_image_quality(img, debug_id)
    if not quality_ok:
        raise HTTPException(400, detail={"code": "QUALITY_FAILED", "message": quality_msg})

    embedding, success, error_msg = _extract_embedding_single(img, debug_id)
    if not success or embedding is None:
        if "Liveness check failed" in (error_msg or ""):
            await log_spoof_attempt(
                failure_reason="SPOOF_DETECTED",
                latitude=emp_lat,
                longitude=emp_lon
            )
        raise HTTPException(400, detail={"code": "NO_FACE", "message": error_msg})

    embedding = embedding / (np.linalg.norm(embedding) + 1e-8)

    result = await vector_db.search(embedding, threshold=0.75)
    if result is None:
        raise HTTPException(404, detail={
            "code": "NO_MATCH",
            "message": "No matching employee found. Similarity below 90% threshold."
        })

    employee_id = result["employee_id"]

    geo_result = {"allowed": True, "distance": None, "overridden": False, "reason": "No GPS provided"}
    if emp_lat is not None and emp_lon is not None:
        geo_result = await validate_employee_location(employee_id, emp_lat, emp_lon)
        if not geo_result["allowed"]:
            await log_spoof_attempt(
                employee_id=employee_id,
                failure_reason="OUT_OF_RANGE",
                latitude=emp_lat,
                longitude=emp_lon
            )
            raise HTTPException(403, detail={
                "code": "OUT_OF_RANGE",
                "message": geo_result["reason"],
                "distance_meters": geo_result["distance"]
            })

    await log_attendance(
        employee_id=employee_id,
        latitude=emp_lat,
        longitude=emp_lon,
        distance_from_dealer=geo_result.get("distance"),
        location_overridden=geo_result.get("overridden", False)
    )

    await log_verification_success(
        employee_id=employee_id,
        similarity_score=result["score"],
        latitude=emp_lat,
        longitude=emp_lon
    )

    elapsed = round((time.perf_counter() - t0) * 1000)
    print(
        f"[AUTO-SEARCH:{debug_id}] ✅ Matched {employee_id} ({result['name']}) "
        f"sim={result['score']:.4f} dist={geo_result.get('distance')}m in {elapsed}ms"
    )

    return {
        "status":              "success",
        "employee_id":         employee_id,
        "employee_name":       result["name"],
        "lms_id":              employee_id,
        "similarity":          round(result["score"], 4),
        "message":             "Attendance marked via auto face search",
        "processing_ms":       elapsed,
        "distance_meters":     geo_result.get("distance"),
        "location_overridden": geo_result.get("overridden", False),
    }


# ─────────────────────────────────────────────────────────────
# 📋 ATTENDANCE LOG ROUTES
# ─────────────────────────────────────────────────────────────

@router.get("/logs")
async def get_attendance_logs():
    return await fetch_logs()


@router.get("/logs/{employee_id}")
async def get_employee_logs(employee_id: str):
    logs = await fetch_logs_for_employee(employee_id)
    if logs is None:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"No logs found for employee {employee_id}"
        })
    return logs


@router.post("/logs/manual")
async def manual_log(body: ManualLogRequest):
    """Admin manually creates an attendance log entry."""
    try:
        log = await create_manual_log(body.employee_id, body.status)
        return {"status": "success", "log": log}
    except ValueError as e:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": str(e)})


@router.patch("/logs/{log_id}")
async def patch_log_status(log_id: str, body: UpdateLogRequest):
    """Admin updates status of an existing attendance log."""
    updated = await update_log_status(log_id, body.status)
    if not updated:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"Log {log_id} not found."
        })
    return {"status": "success", "log_id": log_id, "new_status": body.status}


@router.delete("/logs/{log_id}")
async def remove_log(log_id: str):
    """Admin deletes an attendance log entry."""
    deleted = await delete_log(log_id)
    if not deleted:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"Log {log_id} not found."
        })
    return {"status": "success", "deleted_log_id": log_id}


# ─────────────────────────────────────────────────────────────
# 📤 EXPORT ROUTE  ← fixes the 404
# ─────────────────────────────────────────────────────────────

EXPORT_FIELDS = [
    "id", "employee_id", "employee_name", "status",
    "timestamp", "latitude", "longitude",
    "distance_from_dealer", "location_overridden",
]

@router.get("/export")
async def export_attendance(
    format: str = Query(..., description="Export format: csv | excel | pdf"),
):
    """Export all attendance logs as CSV, Excel, or PDF."""

    logs = await fetch_logs()

    # Normalise: fetch_logs may return a list directly or {"logs": [...]}
    if isinstance(logs, dict):
        logs = logs.get("logs", [])

    if not logs:
        raise HTTPException(404, detail={
            "code": "NO_DATA",
            "message": "No attendance logs found to export."
        })

    fmt = format.lower().strip()

    # ── CSV ───────────────────────────────────────────────────
    if fmt == "csv":
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=EXPORT_FIELDS,
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for log in logs:
            writer.writerow({k: log.get(k, "") for k in EXPORT_FIELDS})

        output.seek(0)
        filename = f"attendance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    # ── Excel ─────────────────────────────────────────────────
    elif fmt == "excel":
        try:
            import openpyxl
            from openpyxl.styles import Font, PatternFill, Alignment
        except ImportError:
            raise HTTPException(500, detail={
                "code": "MISSING_DEPENDENCY",
                "message": "openpyxl is required for Excel export. Run: pip install openpyxl"
            })

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Attendance Logs"

        # Header row
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill("solid", fgColor="1F4E79")
        for col_idx, field in enumerate(EXPORT_FIELDS, start=1):
            cell = ws.cell(row=1, column=col_idx, value=field.replace("_", " ").title())
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center")

        # Data rows
        for row_idx, log in enumerate(logs, start=2):
            for col_idx, field in enumerate(EXPORT_FIELDS, start=1):
                ws.cell(row=row_idx, column=col_idx, value=log.get(field, ""))

        # Auto-fit columns
        for col in ws.columns:
            max_len = max((len(str(cell.value or "")) for cell in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 40)

        buffer = io.BytesIO()
        wb.save(buffer)
        buffer.seek(0)

        filename = f"attendance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        return StreamingResponse(
            buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    # ── PDF ───────────────────────────────────────────────────
    elif fmt == "pdf":
        try:
            from reportlab.lib.pagesizes import landscape, A4
            from reportlab.lib import colors
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import cm
        except ImportError:
            raise HTTPException(500, detail={
                "code": "MISSING_DEPENDENCY",
                "message": "reportlab is required for PDF export. Run: pip install reportlab"
            })

        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=1*cm, rightMargin=1*cm)
        styles = getSampleStyleSheet()
        elements = []

        # Title
        elements.append(Paragraph("Attendance Logs", styles["Title"]))
        elements.append(Paragraph(
            f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            styles["Normal"]
        ))
        elements.append(Spacer(1, 0.4*cm))

        # Table data
        visible_fields = ["employee_id", "employee_name", "status", "timestamp", "distance_from_dealer"]
        headers = [f.replace("_", " ").title() for f in visible_fields]
        data = [headers]
        for log in logs:
            data.append([str(log.get(f, "")) for f in visible_fields])

        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND",  (0, 0), (-1, 0),  colors.HexColor("#1F4E79")),
            ("TEXTCOLOR",   (0, 0), (-1, 0),  colors.white),
            ("FONTNAME",    (0, 0), (-1, 0),  "Helvetica-Bold"),
            ("FONTSIZE",    (0, 0), (-1, 0),  9),
            ("ALIGN",       (0, 0), (-1, -1), "CENTER"),
            ("FONTSIZE",    (0, 1), (-1, -1), 8),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EBF2FA")]),
            ("GRID",        (0, 0), (-1, -1), 0.4, colors.HexColor("#CCCCCC")),
            ("TOPPADDING",  (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        elements.append(table)

        doc.build(elements)
        buffer.seek(0)

        filename = f"attendance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        return StreamingResponse(
            buffer,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    else:
        raise HTTPException(400, detail={
            "code": "INVALID_FORMAT",
            "message": f"Unsupported format '{format}'. Use: csv, excel, or pdf."
        })


# ─────────────────────────────────────────────────────────────
# 📍 LOCATION OVERRIDE ROUTES
# ─────────────────────────────────────────────────────────────

@router.post("/location-override")
async def create_override(
    body: LocationOverrideRequest,
    current_user=Depends(get_current_user)
):
    if current_user["role"] not in ("admin", "dealer", "superadmin"):
        raise HTTPException(403, detail={
            "code": "FORBIDDEN",
            "message": "Only admins or dealers can grant location overrides."
        })

    override = await create_location_override(
        employee_id=body.employee_id,
        dealer_id=current_user["id"],
        override_lat=body.override_latitude,
        override_lon=body.override_longitude,
        reason=body.reason,
        approved_by=current_user["username"],
        valid_until=body.valid_until
    )
    return {"status": "success", "override": override}


@router.delete("/location-override/{override_id}")
async def revoke_override(
    override_id: str,
    current_user=Depends(get_current_user)
):
    if current_user["role"] not in ("admin", "dealer", "superadmin"):
        raise HTTPException(403, detail={
            "code": "FORBIDDEN",
            "message": "Only admins or dealers can revoke location overrides."
        })

    revoked = await revoke_location_override(override_id)
    if not revoked:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"Override {override_id} not found or already inactive."
        })
    return {"status": "success", "revoked_override_id": override_id}


@router.get("/location-overrides")
async def list_overrides(current_user=Depends(get_current_user)):
    # BUG FIX: was current_user.role (attribute) → now current_user["role"] (dict key)
    if current_user["role"] not in ("admin", "dealer", "superadmin"):
        raise HTTPException(403, detail={
            "code": "FORBIDDEN",
            "message": "Access denied."
        })
    overrides = await get_active_overrides(current_user["id"])
    return {"status": "success", "overrides": overrides}


# ─────────────────────────────────────────────────────────────
# 📊 SPOOF STATS
# ─────────────────────────────────────────────────────────────

@router.get("/spoof-stats")
async def get_spoof_stats():
    from ..database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as session:
        weekly = await session.execute(text("""
            SELECT DATE(timestamp) as day, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'SPOOF_DETECTED'
              AND timestamp >= NOW() - INTERVAL '7 days'
            GROUP BY DATE(timestamp)
            ORDER BY day
        """))
        monthly = await session.execute(text("""
            SELECT TO_CHAR(timestamp, 'YYYY-MM') as month, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'SPOOF_DETECTED'
              AND timestamp >= NOW() - INTERVAL '6 months'
            GROUP BY TO_CHAR(timestamp, 'YYYY-MM')
            ORDER BY month
        """))
        out_of_range = await session.execute(text("""
            SELECT DATE(timestamp) as day, COUNT(*) as attempts
            FROM verification_logs
            WHERE failure_reason = 'OUT_OF_RANGE'
              AND timestamp >= NOW() - INTERVAL '7 days'
            GROUP BY DATE(timestamp)
            ORDER BY day
        """))
        total_spoof = (await session.execute(text(
            "SELECT COUNT(*) FROM verification_logs WHERE failure_reason = 'SPOOF_DETECTED'"
        ))).scalar()
        total_out_of_range = (await session.execute(text(
            "SELECT COUNT(*) FROM verification_logs WHERE failure_reason = 'OUT_OF_RANGE'"
        ))).scalar()
        total_success = (await session.execute(text(
            "SELECT COUNT(*) FROM verification_logs WHERE success = true"
        ))).scalar()

        total_all = total_spoof + total_out_of_range + total_success

        weekly_rows      = [{"day": str(r[0]), "attempts": r[1]} for r in weekly.fetchall()]
        monthly_rows     = [{"month": r[0], "attempts": r[1]} for r in monthly.fetchall()]
        out_of_range_rows = [{"day": str(r[0]), "attempts": r[1]} for r in out_of_range.fetchall()]

        return {
            "weekly":               weekly_rows,
            "monthly":              monthly_rows,
            "out_of_range_weekly":  out_of_range_rows,
            "total_spoof_attempts": total_spoof,
            "total_out_of_range":   total_out_of_range,
            "total_successful":     total_success,
            "spoof_rate":           round(total_spoof / total_all * 100, 1) if total_all > 0 else 0,
            "out_of_range_rate":    round(total_out_of_range / total_all * 100, 1) if total_all > 0 else 0,
        }