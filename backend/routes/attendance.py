from fastapi import APIRouter, UploadFile, File, Response, status
import numpy as np
import cv2
from ..services.detector import FaceDetector
from ..services.recognizer import FaceRecognizer
from ..services.liveness import LivenessDetector
from ..services.attendance import find_closest_match, log_attendance
from ..config import settings

router = APIRouter()
detector = FaceDetector()
recognizer = FaceRecognizer()
liveness = LivenessDetector()

@router.post("/verify")
async def verify_face(file: UploadFile = File(...), response: Response = Response()):
    contents = await file.read()
    nparr = np.frombuffer(contents, np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if img is None:
        response.status_code = status.HTTP_400_BAD_REQUEST
        return {"status": "error", "message": "Invalid frame"}

    aligned_face, face_patch = detector.process_frame(img)
    if aligned_face is None or face_patch is None:
        return {"status": "searching", "message": "No face detected"}

    # if not liveness.check_liveness(face_patch):
    #     return {"status": "failed", "message": "Spoofing attempt detected"}

    embedding = recognizer.get_embedding(aligned_face)
    match = await find_closest_match(embedding, settings.MATCH_THRESHOLD)
    if not match:
        return {"status": "searching", "message": "Face not recognized"}

    await log_attendance(match["employee_id"])
    return {
        "status": "success",
        "employee_id": match["employee_id"],
        "name": match["name"],
        "distance": match["distance"]
    }

@router.get("/logs")
async def get_logs(limit: int = 20):
    # unchanged from before
    from ..database import AsyncSessionLocal
    from sqlalchemy import text
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT employee_id, status, timestamp FROM attendance_logs ORDER BY timestamp DESC LIMIT :lim"),
            {"lim": limit}
        )
        logs = [{"employee_id": r[0], "status": r[1], "timestamp": str(r[2])} for r in result.fetchall()]
    return logs