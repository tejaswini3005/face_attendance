# backend/routes/auth.py
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..auth import authenticate_dealer, create_access_token, revoke_token, oauth2_scheme

router = APIRouter()


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    role: str


@router.post("/login", response_model=TokenResponse)
async def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
):
    dealer = await authenticate_dealer(form.username, form.password, db)
    if not dealer:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = await create_access_token(dealer, db)
    return {
        "access_token": token,
        "token_type": "bearer",
        "username": dealer.email,
        "role": dealer.role,
    }


@router.post("/logout")
async def logout(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    await revoke_token(token, db)
    return {"message": "Logged out"}