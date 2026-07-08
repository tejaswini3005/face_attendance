# backend/auth.py
import time
import hashlib
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, delete
from sqlalchemy.orm import selectinload

from .database import get_db
from .config import settings
from .models import Dealer, DealerPermission, Session as SessionModel

JWT_SECRET = settings.JWT_SECRET
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = 8 * 60

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/login")

PERMISSION_MAP = {
    "can_add_employee":      "add_employee",
    "can_delete_employee":   "delete_employee",
    "can_update_face_id":    "update_face_id",
    "can_modify_attendance": "modify_attendance",
    "can_view_all_logs":     "access_reports",
    "can_register_devices":  "admin_controls",
}

_DUMMY_HASH = bcrypt.hashpw(b"dummy-password", bcrypt.gensalt())

# In-memory login lockout. Fine for a single-process deployment; if you run
# multiple workers/instances behind a load balancer, move this to Redis so
# attempts are counted across all of them.
_failed_attempts = defaultdict(list)
_LOCKOUT_THRESHOLD = 5
_LOCKOUT_DURATION = 900  # 15 minutes


def _is_locked_out(username: str) -> bool:
    now = time.time()
    attempts = [t for t in _failed_attempts[username] if now - t < _LOCKOUT_DURATION]
    _failed_attempts[username] = attempts
    return len(attempts) >= _LOCKOUT_THRESHOLD


def _record_failure(username: str):
    _failed_attempts[username].append(time.time())


def _clear_failures(username: str):
    _failed_attempts.pop(username, None)


def _permissions_list(dp: DealerPermission) -> list:
    if dp is None:
        return []
    return [name for col, name in PERMISSION_MAP.items() if getattr(dp, col, False)]


def _hash_token(token: str) -> str:
    # Only the hash is stored in the sessions table, so a DB read alone
    # can't be used to impersonate a dealer.
    return hashlib.sha256(token.encode()).hexdigest()


async def authenticate_dealer(username: str, password: str, db: AsyncSession):
    """Verify credentials for /login. Returns the Dealer row, or None on bad credentials."""
    if _is_locked_out(username):
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in 15 minutes.")

    result = await db.execute(
        select(Dealer)
        .options(selectinload(Dealer.permissions))
        .where(Dealer.email == username)
    )
    dealer = result.scalar_one_or_none()

    if dealer:
        password_ok = bcrypt.checkpw(password.encode(), dealer.hashed_password.encode())
    else:
        bcrypt.checkpw(password.encode(), _DUMMY_HASH)  # keeps timing constant either way
        password_ok = False

    if not dealer or not password_ok:
        _record_failure(username)
        return None

    _clear_failures(username)
    if not dealer.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled")

    return dealer


async def create_access_token(dealer: Dealer, db: AsyncSession) -> str:
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES)
    payload = {"sub": dealer.id, "exp": expires_at}
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

    # Recorded so logout (or an admin) can revoke it before it naturally expires.
    db.add(SessionModel(dealer_id=dealer.id, token=_hash_token(token), expires_at=expires_at))
    await db.commit()
    return token


async def revoke_token(token: str, db: AsyncSession):
    await db.execute(delete(SessionModel).where(SessionModel.token == _hash_token(token)))
    await db.commit()


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    session_result = await db.execute(
        select(SessionModel).where(SessionModel.token == _hash_token(token))
    )
    session_row = session_result.scalar_one_or_none()
    if not session_row or session_row.expires_at < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Session expired or revoked, please log in again")

    # Re-fetch the dealer on every request rather than trusting role/permissions
    # baked into the token — a revoked account or changed permission set takes
    # effect immediately instead of waiting out the token's lifetime.
    result = await db.execute(
        select(Dealer)
        .options(selectinload(Dealer.permissions))
        .where(Dealer.id == payload["sub"])
    )
    dealer = result.scalar_one_or_none()
    if not dealer or not dealer.is_active:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    return {
        "id":          dealer.id,
        "username":    dealer.email,
        "role":        dealer.role,
        "permissions": _permissions_list(dealer.permissions),
    }


def require_role(required_role: str):
    async def role_checker(user=Depends(get_current_user)):
        if user["role"] != required_role:
            raise HTTPException(status_code=403, detail=f"Requires '{required_role}' role")
        return user
    return role_checker


def require_permission(permission_name: str):
    async def permission_checker(user: dict = Depends(get_current_user)):
        if user.get("role") == "super":
            return user
        perms = user.get("permissions", [])
        mapped = PERMISSION_MAP.get(permission_name, permission_name)
        if mapped not in perms and permission_name not in perms:
            raise HTTPException(status_code=403, detail=f"Forbidden: Missing '{permission_name}' permission")
        return user
    return permission_checker