# backend/routes/users.py

from fastapi import APIRouter, Depends, HTTPException, Form
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
import bcrypt
from pydantic import BaseModel

from ..database import get_db
from ..auth import require_role
from ..models import Dealer, DealerPermission

router = APIRouter()

# ---------------------------------------------------------------------------
# Permission Update Schema
# ---------------------------------------------------------------------------

class PermissionUpdate(BaseModel):
    can_add_employee: bool
    can_delete_employee: bool
    can_view_all_logs: bool
    can_register_devices: bool
    can_update_face_id: bool
    can_modify_attendance: bool

# ---------------------------------------------------------------------------
# Create User
# ---------------------------------------------------------------------------

@router.post("/admin/users")
async def create_user(
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form(...),
    can_add_employee: bool = Form(True),
    can_delete_employee: bool = Form(False),
    can_view_all_logs: bool = Form(True),
    can_register_devices: bool = Form(False),
    can_update_face_id: bool = Form(False),
    can_modify_attendance: bool = Form(False),
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):

    hashed = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode()

    try:

        # Create dealer/user
        new_dealer = Dealer(
            name=username,
            email=username,
            hashed_password=hashed,
            role=role
        )

        db.add(new_dealer)

        # Flush to get generated UUID/id
        await db.flush()

        # Create permission row with ALL permissions
        new_permissions = DealerPermission(
            dealer_id=new_dealer.id,
            can_add_employee=can_add_employee,
            can_delete_employee=can_delete_employee,
            can_view_all_logs=can_view_all_logs,
            can_register_devices=can_register_devices,
            can_update_face_id=can_update_face_id,
            can_modify_attendance=can_modify_attendance
        )

        db.add(new_permissions)

        await db.commit()

        return {
            "message":
                f"Dealer {username} created successfully"
        }

    except Exception as e:

        await db.rollback()

        raise HTTPException(
            400,
            f"Error creating dealer: {str(e)}"
        )

# ---------------------------------------------------------------------------
# List Users
# ---------------------------------------------------------------------------


@router.get("/admin/users")
async def list_users(
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):

    # Fetch users WITH permissions attached
    result = await db.execute(

        select(Dealer)
        .options(
            selectinload(Dealer.permissions)
        )
        .order_by(Dealer.created_at.desc())

    )

    users = result.scalars().all()

    return [

        {
            "id": u.id,
            "username": u.email,
            "role": u.role,
            "created_at": str(u.created_at),

            "permissions": {

                "can_add_employee":
                    (
                        u.permissions.can_add_employee
                        if u.permissions
                        else False
                    ),

                "can_delete_employee":
                    (
                        u.permissions.can_delete_employee
                        if u.permissions
                        else False
                    ),

                "can_view_all_logs":
                    (
                        u.permissions.can_view_all_logs
                        if u.permissions
                        else False
                    ),

                "can_register_devices":
                    (
                        u.permissions.can_register_devices
                        if u.permissions
                        else False
                    ),

                "can_update_face_id":
                    (
                        u.permissions.can_update_face_id
                        if u.permissions
                        else False
                    ),

                "can_modify_attendance":
                    (
                        u.permissions.can_modify_attendance
                        if u.permissions
                        else False
                    )
            }
        }

        for u in users
    ]

# ---------------------------------------------------------------------------
# Update Permissions
# ---------------------------------------------------------------------------

@router.put("/admin/users/{user_id}/permissions")
async def update_permissions(
    user_id: str,
    perms: PermissionUpdate,
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):

    result = await db.execute(

        select(DealerPermission).where(
            DealerPermission.dealer_id == user_id
        )

    )

    permission = result.scalars().first()

    # Create permission row if missing
    if not permission:

        permission = DealerPermission(
            dealer_id=user_id,
            can_add_employee=perms.can_add_employee,
            can_delete_employee=perms.can_delete_employee,
            can_view_all_logs=perms.can_view_all_logs,
            can_register_devices=perms.can_register_devices,
            can_update_face_id=perms.can_update_face_id,
            can_modify_attendance=perms.can_modify_attendance
        )

        db.add(permission)

    else:

        # Update existing permissions
        permission.can_add_employee = (
            perms.can_add_employee
        )

        permission.can_delete_employee = (
            perms.can_delete_employee
        )

        permission.can_view_all_logs = (
            perms.can_view_all_logs
        )

        permission.can_register_devices = (
            perms.can_register_devices
        )

        permission.can_update_face_id = (
            perms.can_update_face_id
        )

        permission.can_modify_attendance = (
            perms.can_modify_attendance
        )

    await db.commit()

    return {
        "message":
            "Permissions updated successfully"
    }

# ---------------------------------------------------------------------------
# Delete User
# ---------------------------------------------------------------------------

@router.delete("/admin/users/{user_id}")
async def delete_user(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):

    result = await db.execute(

        select(Dealer).where(
            Dealer.id == user_id
        )

    )

    user = result.scalars().first()

    if not user:

        raise HTTPException(
            404,
            "User not found"
        )

    # Protect primary admin account
    if (
        user.role == "super"
        and user.email == "admin"
    ):

        raise HTTPException(
            400,
            "Cannot delete the primary system admin account"
        )

    await db.delete(user)

    await db.commit()

    return {
        "message":
            "User deleted successfully"
    }

# ---------------------------------------------------------------------------
# Search Employee (Tejaswini's Endpoint)
# ---------------------------------------------------------------------------

@router.get("/admin/search/{employee_id}")
async def search_employee(
    employee_id: str,
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):
    """Search employee by LMS ID — returns registration and attendance status."""

    # Check if employee exists
    emp_result = await db.execute(
        text("SELECT name, created_at FROM employees WHERE employee_id = :eid"),
        {"eid": employee_id}
    )
    employee = emp_result.fetchone()

    if not employee:
        raise HTTPException(404, detail={
            "code": "NOT_FOUND",
            "message": f"No employee found with LMS ID {employee_id}"
        })

    # Check latest attendance log (table uses 'timestamp' column)
    log_result = await db.execute(
        text("""
            SELECT timestamp FROM attendance_logs
            WHERE employee_id = :eid
            ORDER BY timestamp DESC
            LIMIT 1
        """),
        {"eid": employee_id}
    )
    log = log_result.fetchone()

    return {
        "employee_id": employee_id,
        "name":        employee[0],
        "exists":      True,
        "verified":    log is not None,
        "timestamp":   str(log[0]) if log else None,
        "created_at":  str(employee[1]),
    }