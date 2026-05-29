# backend/auth.py
import bcrypt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from .database import get_db
from .models import Dealer

security = HTTPBasic()
router = APIRouter()

class LoginResponse(BaseModel):
    username: str
    role: str

async def get_current_user(
    credentials: HTTPBasicCredentials = Depends(security),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Dealer).where(Dealer.email == credentials.username)
    )
    dealer = result.scalar_one_or_none()

    if not dealer:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not bcrypt.checkpw(credentials.password.encode(), dealer.hashed_password.encode()):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not dealer.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    return {"id": dealer.id, "username": dealer.email, "role": dealer.role}

def require_role(required_role: str):
    async def role_checker(user=Depends(get_current_user)):
        if user["role"] != required_role:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return role_checker

def require_permission(permission_name: str):
    async def permission_checker(user: dict = Depends(get_current_user)):
        if user.get("role") == "super":
            return user
        if not user.get("permissions", {}).get(permission_name):
            raise HTTPException(status_code=403, detail=f"Forbidden: Missing '{permission_name}' permission")
        return user
    return permission_checker

@router.post("/login", response_model=LoginResponse)
async def login(user=Depends(get_current_user)):
    return {"username": user["username"], "role": user["role"]}