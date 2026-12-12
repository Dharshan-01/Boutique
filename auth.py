import hashlib
import hmac
import os
import secrets
from typing import Optional
from fastapi import Request
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

from database import User, SessionLocal

# Prefer SECRET_KEY from environment; fallback keeps local dev sessions working across reloads
_SECRET_KEY = os.environ.get("SECRET_KEY") or os.environ.get("SESSION_SECRET") or "boutique-platform-dev-secret-key-change-in-prod"
_SERIALIZER = URLSafeTimedSerializer(_SECRET_KEY, salt="boutique-auth-session")

CUSTOMER_COOKIE = "boutique_customer_session"
ADMIN_COOKIE = "boutique_admin_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 days


def hash_password(password: str) -> str:
    """Hash a plaintext password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not stored_hash or not plain_password:
        return False
    if stored_hash.startswith("pbkdf2_sha256$"):
        try:
            _, salt, expected_hex = stored_hash.split("$", 2)
            dk = hashlib.pbkdf2_hmac(
                "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 120_000
            )
            return hmac.compare_digest(dk.hex(), expected_hex)
        except ValueError:
            return False
    return False


def create_session_token(user_id: str, role: str, boutique_id: Optional[int]) -> str:
    """Sign a session payload containing user ID, role, and boutique scope."""
    return _SERIALIZER.dumps({"uid": user_id, "role": role, "bid": boutique_id})


def decode_session_token(token: Optional[str]) -> Optional[dict]:
    """Verify and decode a signed session token; returns None if missing, expired, or tampered."""
    if not token:
        return None
    try:
        data = _SERIALIZER.loads(token, max_age=SESSION_MAX_AGE)
        if isinstance(data, dict) and data.get("uid"):
            return data
    except (BadSignature, SignatureExpired):
        return None
    return None


def get_current_customer(request: Request, boutique_id: int) -> Optional[User]:
    """Return the signed-in customer for the active boutique (or None)."""
    token = request.cookies.get(CUSTOMER_COOKIE)
    payload = decode_session_token(token)
    if not payload:
        return None
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == payload["uid"]).first()
        if not user:
            return None
        # Ensure customer belongs to this boutique (or is superadmin)
        if user.boutique_id is not None and user.boutique_id != boutique_id and user.role != "superadmin":
            return None
        db.expunge(user)
        return user


def get_current_admin(request: Request, boutique_id: int) -> Optional[User]:
    """Return the signed-in admin/owner authorized for the active boutique (or None)."""
    token = request.cookies.get(ADMIN_COOKIE)
    payload = decode_session_token(token)
    if not payload:
        return None
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == payload["uid"]).first()
        if not user:
            return None
        if user.role == "superadmin":
            db.expunge(user)
            return user
        if user.role in ("admin", "owner") and user.boutique_id == boutique_id:
            db.expunge(user)
            return user
        return None
