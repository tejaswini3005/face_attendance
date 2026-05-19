from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from typing import List
import numpy as np
import cv2
import base64

# Import the facial recognition and database services
from ..services.detector import FaceDetector
from ..services.recognizer import FaceRecognizer
from ..services.liveness import LivenessDetector
from ..services.attendance import (
    register_employee, 
    list_employees, 
    delete_employee, 
    update_employee_name, 
    update_employee_embedding
)

# Initialize the router and core service instances globally
router = APIRouter()
detector = FaceDetector()
recognizer = FaceRecognizer()
liveness = LivenessDetector()

@router.post("/register")
async def register(
    employee_id: str = Form(...),
    name: str = Form(...),
    files: List[UploadFile] = File(...)
):
    if not employee_id.strip() or not name.strip():
        raise HTTPException(status_code=400, detail="Employee ID and name cannot be empty")

    embeddings_list = []
    for file in files:
        contents = await file.read()
        
        # --- Handle Base64 strings from frontend webcams ---
        if contents.startswith(b"data:image"):
            base64_data = contents.split(b",")[1]
            contents = base64.b64decode(base64_data)

        nparr = np.frombuffer(contents, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            print(f"⚠️ Debug: Failed to decode image {file.filename}")
            continue

        aligned_face, face_patch = detector.process_frame(img)
        print(f"DEBUG -> aligned_face is None: {aligned_face is None}")
        print(f"DEBUG -> face_patch is None: {face_patch is None}")

        if aligned_face is None or face_patch is None:
            print(f"⚠️ Debug: No face detected by InsightFace in {file.filename}")
            continue

        print(f"DEBUG -> face_patch shape: {face_patch.shape}")
        print(f"DEBUG -> face_patch min/max: {face_patch.min()} / {face_patch.max()}")
        cv2.imwrite(f"debug_{file.filename}", face_patch)
        # is_live = liveness.check_liveness(face_patch)
        # print(f"DEBUG -> liveness result for {file.filename}: {is_live}")

        # if not is_live:
        #     print(f"⚠️ Debug: Liveness failed for {file.filename}")
        #     raise HTTPException(status_code=400, detail="Registration failed: Spoofing attempt detected")
        

        # if not liveness.check_liveness(face_patch):
        #     raise HTTPException(status_code=400, detail="Registration failed: Spoofing attempt detected")

        emb = recognizer.get_embedding(aligned_face)
        embeddings_list.append(emb)

    if len(embeddings_list) == 0:
        raise HTTPException(
            status_code=400, 
            detail="Registration failed: No valid faces could be found in the provided files."
        )

    # Compute normalized centroid
    summed = np.sum(embeddings_list, axis=0)
    robust_embedding = summed / np.linalg.norm(summed)

    await register_employee(employee_id, name, robust_embedding)
    return {"message": "Employee registered successfully"}

@router.get("/employees")
async def get_all_employees():
    """Fetches all registered employees for the frontend management table"""
    employees = await list_employees()
    return employees

@router.delete("/employees/{emp_id}")
async def remove_employee(emp_id: str):
    """Deletes an employee from the database"""
    success = await delete_employee(emp_id)
    if not success:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {"message": f"Employee {emp_id} deleted successfully"}

@router.put("/employees/{emp_id}/name")
async def update_name(emp_id: str, name: str = Form(...)):
    """Updates an employee's display name"""
    success = await update_employee_name(emp_id, name)
    if not success:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {"message": "Employee name updated successfully"}

@router.put("/employees/{emp_id}/face")
async def update_face(emp_id: str, files: List[UploadFile] = File(...)):
    """Updates an employee's facial embedding using the same Base64 fallback as registration"""
    embeddings_list = []
    for file in files:
        contents = await file.read()
        
        # --- Handle Base64 strings from frontend webcams ---
        if contents.startswith(b"data:image"):
            base64_data = contents.split(b",")[1]
            contents = base64.b64decode(base64_data)

        nparr = np.frombuffer(contents, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            print(f"⚠️ Debug: Failed to decode image {file.filename}")
            continue

        aligned_face, face_patch = detector.process_frame(img)
        if aligned_face is None or face_patch is None:
            print(f"⚠️ Debug: No face detected by InsightFace in {file.filename}")
            continue

        # if not liveness.check_liveness(face_patch):
        #     raise HTTPException(status_code=400, detail="Update failed: Spoofing attempt detected")

        emb = recognizer.get_embedding(aligned_face)
        embeddings_list.append(emb)

    if len(embeddings_list) == 0:
        raise HTTPException(
            status_code=400, 
            detail="Update failed: No valid faces could be found in the provided files."
        )

    # Compute normalized centroid
    summed = np.sum(embeddings_list, axis=0)
    robust_embedding = summed / np.linalg.norm(summed)

    success = await update_employee_embedding(emp_id, robust_embedding)
    if not success:
        raise HTTPException(status_code=404, detail="Employee not found to update face")
        
    return {"message": "Employee face updated successfully"}