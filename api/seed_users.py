"""Tạo hai tài khoản mẫu cho dashboard (idempotent).

    python -m api.seed_users      # cần SEED_DOCTOR_PASSWORD và SEED_ADMIN_PASSWORD

Kết nối bằng quyền admin của Postgres (như scripts/migrate.py), chỉ chạy trên warehouse local.
Chạy lại sẽ đặt lại mật khẩu và vai trò theo biến môi trường hiện tại.
"""

from __future__ import annotations

import os
import sys

from api.security import hash_password
from common.db import assert_local, connect

ACCOUNTS = [
    ("bacsi", "Bác sĩ", ["doctor"], "SEED_DOCTOR_PASSWORD"),
    ("quantri", "Quản trị viên", ["admin", "doctor"], "SEED_ADMIN_PASSWORD"),
]

UPSERT = """
insert into auth.user_account (username, display_name, password_hash, roles)
values (%s, %s, %s, %s)
on conflict (username) do update
set display_name = excluded.display_name,
    password_hash = excluded.password_hash,
    roles = excluded.roles,
    is_active = true
"""


def upsert_account(conn, username: str, display_name: str, roles: list[str], password: str):
    conn.execute(UPSERT, (username, display_name, hash_password(password), roles))


def main() -> int:
    assert_local("seed_users")
    missing = [env for *_, env in ACCOUNTS if not os.environ.get(env)]
    if missing:
        print(f"Thiếu biến môi trường: {', '.join(missing)}", file=sys.stderr)
        return 1
    with connect("admin", autocommit=True) as conn:
        for username, display_name, roles, env in ACCOUNTS:
            upsert_account(conn, username, display_name, roles, os.environ[env])
            print(f"  ok  {username} {roles}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
