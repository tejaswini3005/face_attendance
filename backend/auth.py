import bcrypt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from .database import get_db
from .models import Dealer, DealerPermission

security = HTTPBasic()
router = APIRouter()

# Maps DB column names to permission string names used by the frontend
PERMISSION_MAP = {
    "can_add_employee":      "add_employee",
    "can_delete_employee":   "delete_employee",
    "can_update_face_id":    "update_face_id",
    "can_modify_attendance": "modify_attendance",
    "can_view_all_logs":     "access_reports",
    "can_register_devices":  "admin_controls",
}


def _permissions_list(dp: DealerPermission) -> list:
    if dp is None:
        return []
    return [name for col, name in PERMISSION_MAP.items() if getattr(dp, col, False)]


class LoginResponse(BaseModel):
    username: str
    role: str
    permissions: list = []


async def get_current_user(
    credentials: HTTPBasicCredentials = Depends(security),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Dealer)
        .options(selectinload(Dealer.permissions))
        .where(Dealer.email == credentials.username)
    )
    dealer = result.scalar_one_or_none()

    if not dealer:
        raise HTTPException(status_code=401, detail="Invalid credentials",
                            headers={"WWW-Authenticate": "Basic"})
    if not bcrypt.checkpw(credentials.password.encode(), dealer.hashed_password.encode()):
        raise HTTPException(status_code=401, detail="Invalid credentials",
                            headers={"WWW-Authenticate": "Basic"})
    if not dealer.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    perms = _permissions_list(dealer.permissions)

    return {
        "id":          dealer.id,
        "username":    dealer.email,
        "role":        dealer.role,
        "permissions": perms,
    }


def require_role(required_role: str):
    async def role_checker(user=Depends(get_current_user)):
        if user["role"] != required_role and required_role == "super":
            raise HTTPException(status_code=403, detail="Requires Super Admin role")
        return user
    return role_checker


def require_permission(permission_name: str):
    async def permission_checker(user: dict = Depends(get_current_user)):
        if user.get("role") == "super":
            return user
        # permission_name is the DB column name e.g. "can_modify_attendance"
        # check both column name and mapped name for flexibility
        perms = user.get("permissions", [])
        mapped = PERMISSION_MAP.get(permission_name, permission_name)
        if mapped not in perms and permission_name not in perms:
            raise HTTPException(status_code=403, detail=f"Forbidden: Missing '{permission_name}' permission")
        return user
    return permission_checker


@router.post("/login", response_model=LoginResponse)
async def login(user=Depends(get_current_user)):
    return {
        "username":    user["username"],
        "role":        user["role"],
        "permissions": user["permissions"],
    }
