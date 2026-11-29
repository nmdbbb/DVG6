"""Băm mật khẩu (bcrypt) và token JWT HS256. JWT_SECRET đọc từ môi trường mỗi lần gọi."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

ALGORITHM = "HS256"
TOKEN_TTL = timedelta(hours=8)


class SecretMissing(RuntimeError):
    pass


def _secret() -> str:
    secret = os.environ.get("JWT_SECRET", "").strip()
    if not secret:
        raise SecretMissing("Chưa cấu hình JWT_SECRET trên máy chủ API.")
    return secret


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


# Băm giả để người dùng không tồn tại tốn thời gian ngang người sai mật khẩu.
DUMMY_HASH = hash_password("dummy-password-for-timing")


def create_token(username: str, role: str, display_name: str) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    expires = now + TOKEN_TTL
    payload = {
        "sub": username,
        "role": role,
        "display_name": display_name,
        "iat": now,
        "exp": expires,
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM), expires


def decode_token(token: str) -> dict:
    """Ném jwt.PyJWTError nếu token sai chữ ký, hết hạn hoặc thiếu claim."""
    return jwt.decode(
        token,
        _secret(),
        algorithms=[ALGORITHM],
        options={"require": ["sub", "role", "exp"]},
    )
