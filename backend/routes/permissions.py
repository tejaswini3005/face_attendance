from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from ..database import get_db
from ..auth import require_role, get_current_user
from ..models import DealerPermission

router = APIRouter()

PERMISSION_MAP = {
    "can_add_employee":      "add_employee",
    "can_delete_employee":   "delete_employee",
    "can_update_face_id":    "update_face_id",
    "can_modify_attendance": "modify_attendance",
    "can_view_all_logs":     "access_reports",
    "can_register_devices":  "admin_controls",
}

ALL_PERMISSIONS = list(PERMISSION_MAP.values())


def dp_to_list(dp: DealerPermission) -> list[str]:
    return [perm_name for col, perm_name in PERMISSION_MAP.items() if getattr(dp, col, False)]


async def get_or_create_dp(dealer_id: str, db: AsyncSession) -> DealerPermission:
    result = await db.execute(
        select(DealerPermission).where(DealerPermission.dealer_id == dealer_id)
    )
    dp = result.scalar_one_or_none()
    if not dp:
        dp = DealerPermission(dealer_id=dealer_id)
        db.add(dp)
        await db.commit()
        await db.refresh(dp)
    return dp


@router.get("/permissions/all")
async def get_all_permissions(_=Depends(require_role("super"))):
    return {"permissions": ALL_PERMISSIONS}


@router.get("/permissions/{dealer_id}")
async def get_user_permissions(
    dealer_id: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_role("super"))
):
    dp = await get_or_create_dp(dealer_id, db)
    return {"user_id": dealer_id, "permissions": dp_to_list(dp)}


@router.get("/my-permissions")
async def get_my_permissions(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user)
):
    if user["role"] == "super":
        return {"permissions": ALL_PERMISSIONS}
    dp = await get_or_create_dp(user["id"], db)
    return {"permissions": dp_to_list(dp)}


@router.post("/permissions/{dealer_id}/grant")
async def grant_permission(
    dealer_id: str,
    permission: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_role("super"))
):
    if permission not in ALL_PERMISSIONS:
        raise HTTPException(400, f"Invalid permission: {permission}. Valid: {ALL_PERMISSIONS}")
    col = next(col for col, name in PERMISSION_MAP.items() if name == permission)
    dp = await get_or_create_dp(dealer_id, db)
    setattr(dp, col, True)
    await db.commit()
    return {"message": f"Permission '{permission}' granted to dealer {dealer_id}"}


@router.delete("/permissions/{dealer_id}/revoke")
async def revoke_permission(
    dealer_id: str,
    permission: str,
    db: AsyncSession = Depends(get_db),
    _=Depends(require_role("super"))
):
    if permission not in ALL_PERMISSIONS:
        raise HTTPException(400, f"Invalid permission: {permission}. Valid: {ALL_PERMISSIONS}")
    col = next(col for col, name in PERMISSION_MAP.items() if name == permission)
    dp = await get_or_create_dp(dealer_id, db)
    setattr(dp, col, False)
    await db.commit()
    return {"message": f"Permission '{permission}' revoked from dealer {dealer_id}"}