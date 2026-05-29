# backend/auth.py
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
import bcrypt
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from .database import get_db

security = HTTPBasic()

async def get_current_user(
    credentials: HTTPBasicCredentials = Depends(security),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        text("SELECT id, username, password_hash, role FROM users WHERE username = :username"),
        {"username": credentials.username}
    )
    user = result.fetchone()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not bcrypt.checkpw(credentials.password.encode('utf-8'), user[2].encode('utf-8')):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"id": user[0], "username": user[1], "role": user[3]}

def require_role(required_role: str):
    async def role_checker(user = Depends(get_current_user)):
        if user["role"] != required_role:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user
    return role_checker

# NEW: Granular Permission Checker!
def require_permission(permission_name: str):
    async def permission_checker(user: dict = Depends(get_current_user)):
        # Super Admins bypass permission checks
        if user.get("role") == "super":
            return user
        
        # Dealers must have the specific permission set to True
        if not user.get("permissions", {}).get(permission_name):
            raise HTTPException(status_code=403, detail=f"Forbidden: Missing '{permission_name}' permission")
        
        return user
    return permission_checker

@router.post("/login", response_model=LoginResponse)
async def login(user = Depends(get_current_user)):
    return {"username": user["username"], "role": user["role"]}
