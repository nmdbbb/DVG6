"""Nạp kết quả phân tích (A3, A5) và mô hình dự báo từ CSV vào schema analytics.

    python -m api.load_analysis_results [--dir DIR]      # hoặc: make load-analysis

Layout file và quy ước: docs/analysis_results_contract.md. Mặc định đọc analysis/results/, nếu thư mục đó
không có file nào của hợp đồng thì dùng analysis/reports/tables/ (đầu ra cục bộ của notebook).

- Mỗi lần nạp idempotent: xóa rồi chèn lại đúng `analysis_version` (A3/A5) hoặc `model_version` (mô hình) trong một
  transaction. Phiên bản cũ được giữ nguyên.
- File thiếu hoặc rỗng nghĩa là không có dòng nào cho khối đó; bảng vẫn tồn tại.
- Chỉ chạy trên warehouse local bằng role etl_writer. API không bao giờ đọc CSV lúc xử lý request.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl
import psycopg

from common.db import REPO_ROOT, assert_local, connect

DEFAULT_DIRS = (
    REPO_ROOT / "analysis" / "results",
    REPO_ROOT / "analysis" / "reports" / "tables",
)

MANIFEST = "manifest.json"
ASSOCIATION_FILE = "03_categorical_independence_tests.csv"
RULES_FILE = "05_association_rules.csv"
MODEL_FILES = ("model_registry.csv", "model_metrics.csv", "model_shift.csv")
CONTRACT_FILES = (MANIFEST, ASSOCIATION_FILE, RULES_FILE, *MODEL_FILES)

PAIR_SEPARATOR = " × "
STATUSES = ("active", "candidate", "retired")


class LoadError(Exception):
    """Lỗi dữ liệu đầu vào; thông báo tiếng Việt, in ra rồi thoát exit 1."""


# ---------------------------------------------------------------- đọc file


def pick_dir(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    for candidate in DEFAULT_DIRS:
        if any((candidate / name).is_file() for name in CONTRACT_FILES):
            return candidate
    return DEFAULT_DIRS[0]


def read_csv(path: Path) -> pl.DataFrame:
    """CSV -> DataFrame. File không có hoặc rỗng (kể cả không có header) cho DataFrame rỗng."""
    if not path.is_file():
        return pl.DataFrame()
    raw = path.read_bytes().lstrip(b"\xef\xbb\xbf")
    if not raw.strip():
        return pl.DataFrame()
    return pl.read_csv(io.BytesIO(raw), infer_schema_length=10000)


def read_manifest(directory: Path) -> dict[str, Any] | None:
    path = directory / MANIFEST
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise LoadError(f"{path.name} không phải JSON hợp lệ: {exc}") from None
    missing = [
        k for k in ("analysis_version", "as_of", "n_total_reports") if data.get(k) in (None, "")
    ]
    if missing:
        raise LoadError(f"{path.name} thiếu khóa: {', '.join(missing)}.")
    return data


# ---------------------------------------------------------------- chuyển đổi giá trị


def parse_time(value: Any, what: str) -> datetime:
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        raise LoadError(f"{what}: '{value}' không phải thời điểm ISO 8601.") from None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def num(value: Any) -> float | None:
    """float hữu hạn hoặc None (NULL, NaN, inf, chuỗi rỗng)."""
    if value is None or value == "":
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def pick(row: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in row and row[name] is not None:
            return row[name]
    return None


def require(row: dict[str, Any], what: str, *names: str) -> Any:
    value = pick(row, *names)
    if value is None or value == "":
        raise LoadError(f"{what}: thiếu cột {' hoặc '.join(names)}.")
    return value


# ---------------------------------------------------------------- A3, A5 (adapter cho tên cột hiện tại)


def association_rows(frame: pl.DataFrame, manifest: dict[str, Any]) -> list[tuple]:
    version = str(manifest["analysis_version"])
    as_of = parse_time(manifest["as_of"], "manifest.as_of")
    out = []
    for row in frame.to_dicts():
        label = str(require(row, ASSOCIATION_FILE, "pair_label", "variable_pair"))
        var_a = pick(row, "var_a")
        var_b = pick(row, "var_b")
        if var_a is None or var_b is None:
            left, sep, right = label.partition(PAIR_SEPARATOR)
            var_a, var_b = (left, right) if sep else (label, "")
        p_value = num(require(row, ASSOCIATION_FILE, "p_value"))
        chi2 = num(require(row, ASSOCIATION_FILE, "chi2", "chi_square"))
        if p_value is None or chi2 is None:
            raise LoadError(f"{ASSOCIATION_FILE}: '{label}' có chi2/p_value không hữu hạn.")
        out.append(
            (
                version,
                as_of,
                label,
                str(var_a),
                str(var_b),
                chi2,
                int(require(row, ASSOCIATION_FILE, "df", "degrees_freedom")),
                p_value,
                num(pick(row, "p_adjusted", "p_adjusted_bonferroni")),
                num(pick(row, "cramers_v")),
                int(require(row, ASSOCIATION_FILE, "n", "reports")),
                num(pick(row, "min_expected_count")),
                (
                    None
                    if pick(row, "expected_cells_below_5") is None
                    else int(pick(row, "expected_cells_below_5"))
                ),
            )
        )
    return out


def rules_rows(frame: pl.DataFrame, manifest: dict[str, Any]) -> list[tuple]:
    version = str(manifest["analysis_version"])
    as_of = parse_time(manifest["as_of"], "manifest.as_of")
    total = int(manifest["n_total_reports"])
    out = []
    for row in frame.to_dicts():
        support = num(require(row, RULES_FILE, "support"))
        confidence = num(require(row, RULES_FILE, "confidence"))
        lift = num(require(row, RULES_FILE, "lift"))
        if support is None or confidence is None or lift is None:
            continue  # conviction vô hạn không ảnh hưởng; support/confidence/lift không hữu hạn thì bỏ luật
        n_reports = pick(row, "n_reports")
        min_support = pick(row, "min_support")
        if min_support is None:
            min_support = manifest.get("min_support")
        if min_support is None:
            raise LoadError(f"{RULES_FILE}: thiếu min_support (cột hoặc khóa trong {MANIFEST}).")
        out.append(
            (
                version,
                as_of,
                str(require(row, RULES_FILE, "antecedent", "antecedents")),
                str(require(row, RULES_FILE, "consequent", "consequents")),
                support,
                confidence,
                lift,
                int(n_reports) if n_reports is not None else round(support * total),
                total,
                float(min_support),
                num(pick(row, "antecedent_support", "antecedent support")),
                num(pick(row, "consequent_support", "consequent support")),
            )
        )
    return out


# ---------------------------------------------------------------- mô hình


def registry_rows(frame: pl.DataFrame) -> list[tuple]:
    out = []
    for row in frame.to_dicts():
        status = str(require(row, "model_registry.csv", "status"))
        if status not in STATUSES:
            raise LoadError(
                f"model_registry.csv: status '{status}' không thuộc {', '.join(STATUSES)}."
            )
        out.append(
            (
                str(require(row, "model_registry.csv", "model_version")),
                status,
                str(require(row, "model_registry.csv", "target")),
                parse_time(require(row, "model_registry.csv", "trained_at"), "trained_at"),
                str(require(row, "model_registry.csv", "train_window")),
            )
        )
    if sum(1 for r in out if r[1] == "active") > 1:
        raise LoadError("model_registry.csv: chỉ được có tối đa một mô hình status=active.")
    return out


def metrics_rows(frame: pl.DataFrame) -> list[tuple]:
    out = []
    for row in frame.to_dicts():
        value = num(require(row, "model_metrics.csv", "metric_value"))
        if value is None:
            continue
        out.append(
            (
                str(require(row, "model_metrics.csv", "model_version")),
                str(require(row, "model_metrics.csv", "metric_name")),
                value,
                int(require(row, "model_metrics.csv", "n")),
                num(pick(row, "threshold")),
                None if pick(row, "eval_window") is None else str(row["eval_window"]),
            )
        )
    return out


def shift_rows(frame: pl.DataFrame) -> list[tuple]:
    out = []
    for row in frame.to_dicts():
        psi = num(require(row, "model_shift.csv", "psi"))
        if psi is None:
            continue
        alert = require(row, "model_shift.csv", "alert")
        out.append(
            (
                str(require(row, "model_shift.csv", "model_version")),
                str(require(row, "model_shift.csv", "feature")),
                psi,
                num(pick(row, "unknown_rate")),
                int(require(row, "model_shift.csv", "n_baseline")),
                int(require(row, "model_shift.csv", "n_current")),
                str(require(row, "model_shift.csv", "baseline_window")),
                str(require(row, "model_shift.csv", "current_window")),
                (
                    alert
                    if isinstance(alert, bool)
                    else str(alert).strip().lower() in ("1", "true", "t", "yes")
                ),
            )
        )
    return out


# ---------------------------------------------------------------- ghi database

INSERT_ASSOCIATION = """
insert into analytics.analysis_association
    (analysis_version, as_of, pair_label, var_a, var_b, chi2, df, p_value, p_adjusted, cramers_v, n,
     min_expected_count, expected_cells_below_5)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
INSERT_RULES = """
insert into analytics.analysis_rules
    (analysis_version, as_of, antecedent, consequent, support, confidence, lift, n_reports, n_total_reports,
     min_support, antecedent_support, consequent_support)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
INSERT_REGISTRY = """
insert into analytics.model_registry (model_version, status, target, trained_at, train_window)
values (%s, %s, %s, %s, %s)
"""
INSERT_METRICS = """
insert into analytics.model_metrics (model_version, metric_name, metric_value, n, threshold, eval_window)
values (%s, %s, %s, %s, %s, %s)
"""
INSERT_SHIFT = """
insert into analytics.model_shift
    (model_version, feature, psi, unknown_rate, n_baseline, n_current, baseline_window, current_window, alert)
values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


def load_analysis(
    conn: psycopg.Connection, manifest: dict[str, Any], assoc: list, rules: list
) -> None:
    version = str(manifest["analysis_version"])
    for table in ("analysis_association", "analysis_rules"):
        conn.execute(
            f"delete from analytics.{table} where analysis_version = %s", (version,)
        )  # noqa: S608
    with conn.cursor() as cur:
        cur.executemany(INSERT_ASSOCIATION, assoc)
        cur.executemany(INSERT_RULES, rules)


def load_models(conn: psycopg.Connection, registry: list, metrics: list, shift: list) -> None:
    versions = [r[0] for r in registry]
    known = set(versions)
    for table, rows in (("model_metrics", metrics), ("model_shift", shift)):
        stray = {r[0] for r in rows} - known
        if stray:
            raise LoadError(
                f"{table}: model_version không có trong model_registry.csv: {', '.join(sorted(stray))}."
            )
    # Xóa registry sẽ cascade sang metrics/shift của đúng các phiên bản này.
    conn.execute("delete from analytics.model_registry where model_version = any(%s)", (versions,))
    if any(r[1] == "active" for r in registry):
        conn.execute(
            "update analytics.model_registry set status = 'retired' where status = 'active'"
        )
    with conn.cursor() as cur:
        cur.executemany(INSERT_REGISTRY, registry)
        cur.executemany(INSERT_METRICS, metrics)
        cur.executemany(INSERT_SHIFT, shift)


# ---------------------------------------------------------------- main


def run(directory: Path) -> int:
    print(f"Thư mục kết quả: {directory}")
    manifest = read_manifest(directory)
    assoc_frame = read_csv(directory / ASSOCIATION_FILE)
    rules_frame = read_csv(directory / RULES_FILE)
    registry_frame = read_csv(directory / "model_registry.csv")
    metrics_frame = read_csv(directory / "model_metrics.csv")
    shift_frame = read_csv(directory / "model_shift.csv")

    has_analysis_files = (directory / ASSOCIATION_FILE).is_file() or (
        directory / RULES_FILE
    ).is_file()
    if manifest is None and has_analysis_files:
        raise LoadError(
            f"Có file A3/A5 nhưng thiếu {MANIFEST} (analysis_version, as_of, n_total_reports, min_support). "
            "Xem docs/analysis_results_contract.md, mục 'Việc cần làm cho người phụ trách phân tích'."
        )

    assoc = association_rows(assoc_frame, manifest) if manifest and assoc_frame.height else []
    rules = rules_rows(rules_frame, manifest) if manifest and rules_frame.height else []
    registry = registry_rows(registry_frame) if registry_frame.height else []
    metrics = metrics_rows(metrics_frame) if registry and metrics_frame.height else []
    shift = shift_rows(shift_frame) if registry and shift_frame.height else []

    if not manifest and not registry:
        print(
            "Không có file kết quả nào theo hợp đồng; các bảng analysis_*/model_* giữ nguyên (có thể rỗng)."
        )
        return 0

    try:
        with connect("etl_writer") as conn:
            if manifest:
                load_analysis(conn, manifest, assoc, rules)
                print(
                    f"  analysis {manifest['analysis_version']}: {len(assoc)} cặp A3, {len(rules)} luật A5"
                    + (
                        "  (file rỗng: khối này sẽ hiện trạng thái trống)"
                        if not (assoc or rules)
                        else ""
                    )
                )
            if registry:
                load_models(conn, registry, metrics, shift)
                print(
                    f"  mô hình: {len(registry)} phiên bản, {len(metrics)} metric, {len(shift)} dòng shift"
                )
    except (
        psycopg.errors.ReadOnlySqlTransaction,
        psycopg.errors.InsufficientPrivilege,
    ):
        raise LoadError(
            "Cơ sở dữ liệu đang ở chế độ chỉ đọc hoặc role etl_writer không có quyền ghi. "
            "Nạp kết quả phân tích chỉ chạy trên warehouse local đã `make migrate` (migration 009); "
            "kho Neon nhận kết quả qua `make publish`."
        ) from None
    except psycopg.errors.UndefinedTable:
        raise LoadError(
            "Chưa có bảng kết quả phân tích. Chạy `make migrate` (migration 009) trước."
        ) from None
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="Thư mục chứa CSV/manifest.json (mặc định analysis/results/).",
    )
    args = parser.parse_args(argv)
    assert_local("load_analysis_results")
    try:
        return run(pick_dir(args.dir))
    except LoadError as exc:
        print(f"LỖI: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
