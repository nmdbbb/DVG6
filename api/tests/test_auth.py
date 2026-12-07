import os
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import create_engine

import api.routers.auth as auth_router
from api.deps import DB_URL
from api.main import app
from api.security import ALGORITHM
from api.tests.conftest import ADMIN, DOCTOR, assert_envelope
from common.db import connect


def login(client, account, role, password=None):
    return client.post(
        "/auth/login",
        json={
            "username": account["username"],
            "password": password or account["password"],
            "role": role,
        },
    )


def make_token(secret=None, role="admin", exp_delta=timedelta(hours=1)):
    now = datetime.now(UTC)
    payload = {"sub": "x", "role": role, "display_name": "X", "iat": now, "exp": now + exp_delta}
    return jwt.encode(payload, secret or os.environ["JWT_SECRET"], algorithm=ALGORITHM)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_login_ok(client):
    r = login(client, DOCTOR, "doctor")
    assert r.status_code == 200
    data = assert_envelope(r.json())
    assert data["role"] == "doctor"
    assert data["display_name"] == DOCTOR["username"]
    assert data["access_token"]
    expires = datetime.fromisoformat(data["expires_at"])
    assert timedelta(hours=7, minutes=55) < expires - datetime.now(UTC) <= timedelta(hours=8)


def test_login_sets_last_login_at(client):
    login(client, DOCTOR, "doctor")
    with connect("admin") as conn:
        (ts,) = conn.execute(
            "select last_login_at from auth.user_account where username = %s",
            (DOCTOR["username"],),
        ).fetchone()
    assert ts is not None


def test_login_wrong_password_401(client):
    assert login(client, DOCTOR, "doctor", password="sai-mat-khau").status_code == 401


def test_login_unknown_user_same_message_as_wrong_password(client):
    wrong = login(client, DOCTOR, "doctor", password="sai-mat-khau")
    unknown = login(client, {"username": "khong_ton_tai", "password": "x"}, "doctor")
    assert unknown.status_code == 401
    assert unknown.json() == wrong.json()


def test_login_disallowed_role_403(client):
    assert login(client, DOCTOR, "admin").status_code == 403


def test_login_role_outside_enum_422(client):
    assert login(client, DOCTOR, "superuser").status_code == 422


def test_login_inactive_user_401(client):
    with connect("admin", autocommit=True) as conn:
        conn.execute(
            "update auth.user_account set is_active = false where username = %s",
            (DOCTOR["username"],),
        )
        try:
            assert login(client, DOCTOR, "doctor").status_code == 401
        finally:
            conn.execute(
                "update auth.user_account set is_active = true where username = %s",
                (DOCTOR["username"],),
            )


def test_login_succeeds_when_database_is_read_only(client, monkeypatch):
    """Cập nhật last_login_at là best-effort: DB chỉ đọc vẫn đăng nhập được."""
    ro_engine = create_engine(
        DB_URL, connect_args={"options": "-c default_transaction_read_only=on"}
    )
    monkeypatch.setattr(auth_router, "engine", ro_engine)
    try:
        assert login(client, DOCTOR, "doctor").status_code == 200
    finally:
        ro_engine.dispose()


def test_me_returns_active_role(doctor_client, admin_client):
    d = assert_envelope(doctor_client.get("/auth/me").json())
    assert d["username"] == DOCTOR["username"] and d["role"] == "doctor"
    a = assert_envelope(admin_client.get("/auth/me").json())
    assert a["username"] == ADMIN["username"] and a["role"] == "admin"


def test_missing_token_401(client):
    for path in ["/auth/me", "/meta/sources", "/catalog/tables"]:
        r = client.get(path)
        assert r.status_code == 401, path
        assert r.headers["www-authenticate"] == "Bearer"


def test_expired_token_401(client):
    token = make_token(exp_delta=timedelta(seconds=-10))
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_token_signed_with_other_secret_401(client):
    token = make_token(secret="mot-secret-khac-hoan-toan-0123456789abcdef")
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_garbage_token_401(client):
    assert client.get("/auth/me", headers=bearer("khong.phai.jwt")).status_code == 401


def test_doctor_cannot_call_admin_routes(doctor_client):
    assert doctor_client.get("/meta/sources").status_code == 403
    assert doctor_client.get("/catalog/tables").status_code == 403


def test_admin_can_call_admin_routes(admin_client):
    r = admin_client.get("/meta/sources")
    assert r.status_code == 200
    assert_envelope(r.json())
    assert admin_client.get("/catalog/tables").status_code == 200


def test_admin_logged_in_as_doctor_gets_403_on_admin_routes(client):
    """Vai trò đang dùng (trong token) quyết định quyền, không phải danh sách vai trò."""
    r = login(client, ADMIN, "doctor")
    assert r.status_code == 200
    h = bearer(r.json()["data"]["access_token"])
    assert client.get("/meta/sources", headers=h).status_code == 403


@pytest.mark.parametrize("path", ["/health", "/docs", "/openapi.json"])
def test_public_paths_need_no_token(client, path):
    assert client.get(path).status_code == 200


def test_every_route_is_guarded_except_public(client):
    """Mọi route (trừ health, login, docs, openapi) phải đòi token."""
    public = {"/health", "/auth/login", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    for route in app.routes:
        path = getattr(route, "path", "")
        if path in public or "{" in path:
            continue
        for method in getattr(route, "methods", set()) - {"HEAD", "OPTIONS"}:
            r = client.request(method, path)
            assert r.status_code == 401, f"{method} {path} không đòi token"
