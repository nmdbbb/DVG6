"""Bảng chỉ dùng làm fixture cho CI, không thuộc sản phẩm.

`source_demo` là nguồn giả có seed, giữ lại để CI kiểm đường ingest (idempotent, live/mock)
khi không có ZIP VAERS. Nó không đi qua transform/quality và không hiện trên dashboard:
catalog và bước profile của quality bỏ qua các bảng dưới đây.
"""

from __future__ import annotations

CI_FIXTURE_TABLES: frozenset[str] = frozenset({"raw.source_demo_records"})


def is_ci_fixture(schema: str, table: str) -> bool:
    return f"{schema}.{table}" in CI_FIXTURE_TABLES
