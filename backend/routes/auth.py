from fastapi import APIRouter, Depends
from pydantic import BaseModel
from ..auth import get_current_user

router = APIRouter()

class LoginResponse(BaseModel):
    username: str
    role: str

@router.post("/login", response_model=LoginResponse)
async def login(user = Depends(get_current_user)):
    return {"username": user["username"], "role": user["role"]}