# backend/auth.py
from typing import Optional
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from pydantic import BaseModel

from .database import get_db
from .models import Dealer

router = APIRouter()
security = HTTPBasic(auto_error=False)

class LoginResponse(BaseModel):
    username: str
    role: str

async def get_current_user(credentials: Optional[HTTPBasicCredentials] = Depends(security), db: AsyncSession = Depends(get_db)):
    # 1. Manually handle missing credentials to avoid WWW-Authenticate Basic prompting/caching
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    # 2. Fetch user WITH their permissions loaded
    result = await db.execute(
        select(Dealer).options(selectinload(Dealer.permissions)).where(Dealer.email == credentials.username)
    )
    user = result.scalars().first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )
        
    # 3. Verify password
    is_password_correct = bcrypt.checkpw(
        credentials.password.encode('utf-8'), 
        user.hashed_password.encode('utf-8')
    )
    
    if not is_password_correct:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )
    
    # 3. Extract permissions into a dictionary safely (dual-key support)
    PERMISSION_MAP = {
        "can_add_employee":      "add_employee",
        "can_delete_employee":   "delete_employee",
        "can_update_face_id":    "update_face_id",
        "can_modify_attendance": "modify_attendance",
        "can_view_all_logs":     "access_reports",
        "can_register_devices":  "admin_controls",
    }
    
    perms = user.permissions
    permissions_dict = {}
    if perms:
        for col, api_name in PERMISSION_MAP.items():
            val = getattr(perms, col, False)
            permissions_dict[col] = val
            permissions_dict[api_name] = val
    else:
        for col, api_name in PERMISSION_MAP.items():
            permissions_dict[col] = False
            permissions_dict[api_name] = False
        
    return {
        "id": user.id, 
        "username": user.email, 
        "role": user.role,
        "permissions": permissions_dict
    }

# Original role checker (Used for strictly Super Admin routes like adding dealers)
def require_role(required_role: str):
    async def role_checker(user: dict = Depends(get_current_user)):
        if required_role == "super" and user.get("role") != "super":
            raise HTTPException(status_code=403, detail="Requires Super Admin role")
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