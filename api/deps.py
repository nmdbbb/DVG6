"""Connection pool và settings. API kết nối bằng role api_reader: chỉ SELECT trên analytics + meta."""

from __future__ import annotations

import os
from collections.abc import Iterator

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import URL, Connection, create_engine

from api.schemas.auth import CurrentUser
from api.security import SecretMissing, decode_token


def _db_url() -> URL | str:
    """Kho dùng chung khi API_DATABASE_URL có giá trị (lúc deploy), ngược lại là Postgres local."""
    shared = os.environ.get("API_DATABASE_URL", "").strip()
    if shared:
        # Neon/Supabase cấp URL dạng postgresql://... ; ép dùng driver psycopg v3.
        return shared.replace("postgresql://", "postgresql+psycopg://", 1)
    return URL.create(
        "postgresql+psycopg",
        username=os.environ.get("API_DB_USER", "api_reader"),
        password=os.environ.get("API_READER_PASSWORD", "change_me"),
        host=os.environ.get("POSTGRES_HOST", "localhost"),
        port=int(os.environ.get("POSTGRES_PORT", "5432")),
        database=os.environ.get("POSTGRES_DB", "qtdl"),
    )


DB_URL = _db_url()

engine = create_engine(DB_URL, pool_size=5, max_overflow=5, pool_pre_ping=True)

# Schema được phép hiện trong catalog (chỉ metadata: tên, kiểu, comment — không đọc dữ liệu).
CATALOG_SCHEMAS = ("raw", "staging", "core", "analytics", "meta")


def get_conn() -> Iterator[Connection]:
    with engine.connect() as conn:
        yield conn


_bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> CurrentUser:
    """Đọc Authorization: Bearer. Tin claim trong token, không truy vấn database mỗi request."""
    if creds is None:
        raise _unauthorized("Cần đăng nhập.")
    try:
        claims = decode_token(creds.credentials)
    except SecretMissing as exc:
        raise HTTPException(500, str(exc)) from exc
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Phiên đăng nhập đã hết hạn.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Token không hợp lệ.") from exc
    if claims["role"] not in ("doctor", "admin"):
        raise _unauthorized("Token không hợp lệ.")
    return CurrentUser(
        username=claims["sub"],
        display_name=claims.get("display_name", claims["sub"]),
        role=claims["role"],
    )


def require_role(*roles: str):
    """Chỉ cho vai trò đang dùng (trong token) nằm trong `roles`; còn lại 403."""

    def check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(403, "Vai trò hiện tại không được phép truy cập chức năng này.")
        return user

    return check
