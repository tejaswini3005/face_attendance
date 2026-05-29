from fastapi import APIRouter, Depends, HTTPException, Form
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import bcrypt
from ..database import get_db
from ..auth import require_role
from ..models import Dealer, DealerPermission

router = APIRouter()


@router.post("/admin/users")
async def create_user(
    username: str = Form(...),
    password: str = Form(...),
    role: str = Form(...),
    db: AsyncSession = Depends(get_db),
    _=Depends(require_role("super"))
):
    if role not in ["super", "dealer"]:
        raise HTTPException(400, "Role must be 'super' or 'dealer'")

    # Check for duplicate email/username
    existing = await db.execute(select(Dealer).where(Dealer.email == username))
    if existing.scalar_one_or_none():
        raise HTTPException(400, "Username already exists")

    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    dealer = Dealer(email=username, name=username, hashed_password=hashed, role=role)
    db.add(dealer)
    await db.flush()  # get dealer.id before commit

    # Auto-create a default DealerPermission row for dealers
    if role == "dealer":
        dp = DealerPermission(dealer_id=dealer.id)
        db.add(dp)

    await db.commit()
    return {"message": f"User {username} created with role {role}"}


@router.get("/admin/users")
async def list_users(
    db: AsyncSession = Depends(get_db),
    _=Depends(require_role("super"))
):
    result = await db.execute(select(Dealer).order_by(Dealer.created_at))
    dealers = result.scalars().all()
    return [
        {
            "id": d.id,
            "username": d.email,
            "role": d.role,
            "created_at": str(d.created_at)
        }
        for d in dealers
    ]


@router.delete("/admin/users/{user_id}")
async def delete_user(
    user_id: str,  # UUID string, not int
    db: AsyncSession = Depends(get_db),
    _=Depends(require_role("super"))
):
    result = await db.execute(select(Dealer).where(Dealer.id == user_id))
    dealer = result.scalar_one_or_none()
    if not dealer:
        raise HTTPException(404, "User not found")
    await db.delete(dealer)
    await db.commit()
    return {"message": "User deleted successfully"}