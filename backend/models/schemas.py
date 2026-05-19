from pydantic import BaseModel

class RegisterRequest(BaseModel):
    employee_id: str
    name: str

class VerifyResponse(BaseModel):
    employee_id: str
    name: str
    liveness_passed: bool
    distance: float

class AttendanceLog(BaseModel):
    employee_id: str
    status: str
    timestamp: str