"""Test chạy trên database thật (không mock). Cần đã chạy `make all` trước `make test`.

Tài khoản test được tạo ngay trong fixture (không phụ thuộc pipeline VAERS) nên CI chỉ chạy
source_demo vẫn đủ.
"""

import os

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("JWT_SECRET"):
    os.environ["JWT_SECRET"] = "test-secret-only-for-pytest-0123456789abcdef"

from api.main import app  # noqa: E402
from api.seed_users import upsert_account  # noqa: E402
from common.db import connect  # noqa: E402

DOCTOR = {"username": "test_bacsi", "password": "doctor-pass-123", "roles": ["doctor"]}
ADMIN = {"username": "test_quantri", "password": "admin-pass-123", "roles": ["admin", "doctor"]}


@pytest.fixture(scope="session", autouse=True)
def test_accounts():
    """Tạo (và dọn) hai tài khoản test bằng quyền admin của Postgres."""
    with connect("admin", autocommit=True) as conn:
        for acc in (DOCTOR, ADMIN):
            upsert_account(conn, acc["username"], acc["username"], acc["roles"], acc["password"])
        yield
        conn.execute(
            "delete from auth.user_account where username = any(%s)",
            ([DOCTOR["username"], ADMIN["username"]],),
        )


@pytest.fixture(scope="session")
def client() -> TestClient:
    """Client chưa đăng nhập."""
    return TestClient(app)


def _logged_in(account: dict, role: str) -> TestClient:
    c = TestClient(app)
    r = c.post(
        "/auth/login",
        json={"username": account["username"], "password": account["password"], "role": role},
    )
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = f"Bearer {r.json()['data']['access_token']}"
    return c


@pytest.fixture(scope="session")
def doctor_client(test_accounts) -> TestClient:
    return _logged_in(DOCTOR, "doctor")


@pytest.fixture(scope="session")
def admin_client(test_accounts) -> TestClient:
    return _logged_in(ADMIN, "admin")


def assert_envelope(body: dict) -> list | dict:
    assert set(body) == {"data", "meta"}
    assert {"as_of", "row_count", "source"} <= set(body["meta"])
    if isinstance(body["data"], list):
        assert body["meta"]["row_count"] == len(body["data"])
    return body["data"]
