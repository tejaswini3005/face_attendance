from fastapi import APIRouter, Depends, HTTPException, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
import bcrypt
from ..database import get_db
from ..auth import require_role

router = APIRouter()

@router.post("/admin/users")
async def create_user(
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form(...),
    db: AsyncSession = Depends(get_db),
    _ = Depends(require_role("super"))
):
    if role not in ['super', 'dealer']:
        raise HTTPException(400, "Role must be 'super' or 'dealer'")
    hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode()
    try:
        await db.execute(
            text("INSERT INTO users (username, password_hash, role) VALUES (:username, :hash, :role)"),
            {"username": username, "hash": hashed, "role": role}
        )
        await db.commit()
        return {"message": f"User {username} created with role {role}"}
    except Exception as e:
        await db.rollback()
        raise HTTPException(400, f"Username already exists or error: {str(e)}")

@router.get("/admin/users")
async def list_users(db: AsyncSession = Depends(get_db), _ = Depends(require_role("super"))):
    result = await db.execute(text("SELECT id, username, role, created_at FROM users ORDER BY id"))
    users = result.fetchall()
    return [{"id": u[0], "username": u[1], "role": u[2], "created_at": str(u[3])} for u in users]

@router.delete("/admin/users/{user_id}")
async def delete_user(user_id: int, db: AsyncSession = Depends(get_db), _ = Depends(require_role("super"))):
    # Prevent deleting the last super user (optional)
    result = await db.execute(text("DELETE FROM users WHERE id = :uid RETURNING id"), {"uid": user_id})
    await db.commit()
    if result.rowcount == 0:
        raise HTTPException(404, "User not found")
    return {"message": f"User {user_id} deleted"}