"""Đăng nhập chọn vai trò (doctor | admin) và thông tin người dùng hiện tại."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from api.deps import engine, get_current_user
from api.schemas.auth import CurrentUser, LoginRequest, LoginResult
from api.schemas.common import Envelope, envelope
from api.security import DUMMY_HASH, SecretMissing, create_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

BAD_CREDENTIALS = "Tên đăng nhập hoặc mật khẩu không đúng."


@router.post("/login", response_model=Envelope[LoginResult])
def login(body: LoginRequest):
    try:
        with engine.connect() as conn:
            row = (
                conn.execute(
                    text(
                        "select display_name, password_hash, roles, is_active "
                        "from auth.user_account where username = :u"
                    ),
                    {"u": body.username},
                )
                .mappings()
                .first()
            )
    except ProgrammingError as exc:  # bảng auth chưa có (vd. kho dùng chung chỉ đọc)
        raise HTTPException(
            503,
            "Cơ sở dữ liệu này chưa có bảng tài khoản (auth.user_account); không thể đăng nhập.",
        ) from exc

    # Luôn băm một lần, kể cả khi không có user, để thời gian phản hồi không lộ tên đăng nhập.
    ok = verify_password(body.password, row["password_hash"] if row else DUMMY_HASH)
    if row is None or not ok or not row["is_active"]:
        raise HTTPException(401, BAD_CREDENTIALS)
    if body.role not in row["roles"]:
        raise HTTPException(403, "Tài khoản này không được phép dùng vai trò đã chọn.")

    try:
        token, expires = create_token(body.username, body.role, row["display_name"])
    except SecretMissing as exc:
        raise HTTPException(500, str(exc)) from exc

    _touch_last_login(body.username)
    return envelope(
        {
            "access_token": token,
            "role": body.role,
            "display_name": row["display_name"],
            "expires_at": expires,
        },
        source="auth.user_account",
    )


def _touch_last_login(username: str) -> None:
    """Best-effort: database chỉ đọc hoặc thiếu quyền thì bỏ qua, vẫn đăng nhập được."""
    try:
        with engine.begin() as conn:
            conn.execute(
                text("update auth.user_account set last_login_at = now() where username = :u"),
                {"u": username},
            )
    except DBAPIError:
        pass


@router.get("/me", response_model=Envelope[CurrentUser])
def me(user: CurrentUser = Depends(get_current_user)):
    return envelope(user.model_dump(), source="token")
