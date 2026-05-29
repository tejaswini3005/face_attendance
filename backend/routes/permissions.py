from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from ..database import get_db
from ..auth import require_role, get_current_user

router = APIRouter()

ALL_PERMISSIONS = [
    "add_employee",
    "delete_employee",
    "update_face_id",
    "modify_attendance",
    "access_reports",
    "admin_controls",
]

@router.get("/permissions/all")
async def get_all_permissions(_=Depends(require_role("super"))):
    return {"permissions": ALL_PERMISSIONS}



@router.get("/permissions/{user_id}")
async def get_user_permissions(
    user_id: int,
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):
    result = await db.execute(
        text("SELECT permission FROM permissions WHERE user_id = :uid"),
        {"uid": user_id}
    )
    perms = [row[0] for row in result.fetchall()]
    return {"user_id": user_id, "permissions": perms}



@router.get("/my-permissions")
async def get_my_permissions(
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user)
):
    if user["role"] == "super":
        return {"permissions": ALL_PERMISSIONS}
    result = await db.execute(
        text("SELECT permission FROM permissions WHERE user_id = :uid"),
        {"uid": user["id"]}
    )
    perms = [row[0] for row in result.fetchall()]
    return {"permissions": perms}




@router.post("/permissions/{user_id}/grant")
async def grant_permission(
    user_id: int,
    permission: str,
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):
    if permission not in ALL_PERMISSIONS:
        raise HTTPException(400, f"Invalid permission: {permission}")
    try:
        await db.execute(
            text("INSERT INTO permissions (user_id, permission) VALUES (:uid, :perm) ON CONFLICT DO NOTHING"),
            {"uid": user_id, "perm": permission}
        )
        await db.commit()
        return {"message": f"Permission '{permission}' granted to user {user_id}"}
    except Exception as e:
        await db.rollback()
        raise HTTPException(400, str(e))



@router.delete("/permissions/{user_id}/revoke")
async def revoke_permission(
    user_id: int,
    permission: str,
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):
    await db.execute(
        text("DELETE FROM permissions WHERE user_id = :uid AND permission = :perm"),
        {"uid": user_id, "perm": permission}
    )
    await db.commit()
    return {"message": f"Permission '{permission}' revoked from user {user_id}"}