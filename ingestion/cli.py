"""CLI nạp dữ liệu.

python -m ingestion.cli list-sources
python -m ingestion.cli run --source source_demo --since 2022-01-01 --limit 1000
python -m ingestion.cli run --source source_demo --endpoint mock
python -m ingestion.cli run --source source_demo --dry-run
python -m ingestion.cli run-all

--endpoint mặc định lấy từ biến môi trường SOURCE_MODE (live nếu không đặt), nên
`make ingest SOURCE_MODE=mock` chuyển cả pipeline sang mock mà không đổi lệnh.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

import typer

from common.db import assert_local
from ingestion import loader, registry
from ingestion.base import SOURCE_MODES
from ingestion.sources.vaers import DEFAULT_MANIFEST

app = typer.Typer(add_completion=False, no_args_is_help=True)


def _parse_since(value: str | None) -> date | None:
    return datetime.strptime(value, "%Y-%m-%d").date() if value else None


def _mode(value: str | None, since: str | None = None) -> str:
    assert_local("ingest")
    mode = (value or os.environ.get("SOURCE_MODE") or "live").strip().lower()
    if mode not in SOURCE_MODES:
        raise typer.BadParameter(f"--endpoint / SOURCE_MODE phải là {' | '.join(SOURCE_MODES)}")
    if mode == "mock" and since:
        # Kiểm trước khi tạo lô, để không sinh lô failed vô nghĩa.
        raise typer.BadParameter(
            "mock phát lại snapshot live gần nhất, không lọc --since. "
            "Chạy live với --since trước, rồi mới chạy mock."
        )
    return mode


ENDPOINT_HELP = "live (nguồn thật) | mock (mock_server). Mặc định: $SOURCE_MODE, không có thì live."


def _report(result: loader.BatchResult) -> None:
    color = "green" if result.status == "success" else "yellow"
    typer.secho(
        f"[{result.source}] {result.mode} {result.status}: fetched={result.rows_fetched} "
        f"new_rows={result.row_count} batch={result.batch_id}"
        + (f" snapshot={result.snapshot_dir}" if result.snapshot_dir else ""),
        fg=color,
    )


@app.command("list-sources")
def list_sources() -> None:
    for name, cls in sorted(registry.SOURCES.items()):
        typer.echo(f"{name:20s} -> {cls.raw_table}  (mock: {cls.mock_format})")


@app.command()
def run(
    source: str = typer.Option(..., "--source", "-s", help="Tên nguồn trong registry."),
    endpoint: str = typer.Option(None, "--endpoint", "-e", help=ENDPOINT_HELP),
    since: str = typer.Option(None, help="Chỉ lấy bản ghi từ ngày này (YYYY-MM-DD). Chỉ live."),
    limit: int = typer.Option(None, help="Giới hạn số bản ghi, để chạy thử nhanh."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Chỉ đếm bản ghi, không ghi gì."),
) -> None:
    _report(
        loader.run(
            registry.get(source), _parse_since(since), limit, dry_run, _mode(endpoint, since)
        )
    )


@app.command("run-all")
def run_all(
    endpoint: str = typer.Option(None, "--endpoint", "-e", help=ENDPOINT_HELP),
    since: str = typer.Option(None, help="YYYY-MM-DD"),
    limit: int = typer.Option(None),
) -> None:
    """Nạp mọi nguồn của sản phẩm (bỏ qua fixture CI như source_demo)."""
    mode = _mode(endpoint, since)
    for name in registry.PRODUCT_SOURCES:
        _report(loader.run(registry.get(name), _parse_since(since), limit, mode=mode))


@app.command("run-vaers-all")
def run_vaers_all(
    endpoint: str = typer.Option(None, "--endpoint", "-e", help=ENDPOINT_HELP),
    limit: int = typer.Option(None, help="Giới hạn số bản ghi mỗi connector (dùng thử)."),
    snapshot_as_of: str = typer.Option(
        None,
        "--snapshot-as-of",
        help="Chọn snapshot theo ngày YYYY-MM-DD; mặc định mới nhất mỗi năm.",
    ),
) -> None:
    """Nạp ba bảng VAERS theo snapshot mới nhất hoặc ngày snapshot đã chọn."""
    mode = _mode(endpoint)
    if mode != "live":
        raise typer.BadParameter(
            "Nạp tất cả năm cần SOURCE_MODE=live. Mock chỉ phát lại snapshot gần nhất "
            "của mỗi connector."
        )
    manifest_path = Path(os.environ.get("VAERS_MANIFEST", DEFAULT_MANIFEST))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    datasets = manifest.get("datasets", [manifest])
    years = sorted({int(dataset["year"]) for dataset in datasets})
    requested_year = os.environ.get("VAERS_YEAR")
    if requested_year:
        years = [year for year in years if year == int(requested_year)]
        if not years:
            raise typer.BadParameter(f"VAERS_YEAR={requested_year} không có trong manifest")
    if snapshot_as_of:
        try:
            date.fromisoformat(snapshot_as_of)
        except ValueError as exc:
            raise typer.BadParameter("--snapshot-as-of phải theo định dạng YYYY-MM-DD") from exc
    previous_year = os.environ.get("VAERS_YEAR")
    previous_as_of = os.environ.get("VAERS_SNAPSHOT_AS_OF")
    try:
        for year in years:
            os.environ["VAERS_YEAR"] = str(year)
            if snapshot_as_of:
                os.environ["VAERS_SNAPSHOT_AS_OF"] = snapshot_as_of
            else:
                os.environ.pop("VAERS_SNAPSHOT_AS_OF", None)
            typer.secho(f"Nạp VAERS năm {year}", bold=True)
            for name in ("vaers_data", "vaers_symptoms", "vaers_vax"):
                result = loader.run(registry.get(name), None, limit, mode=mode)
                _report(result)
                if result.status != "success":
                    raise typer.Exit(1)
    finally:
        if previous_year is None:
            os.environ.pop("VAERS_YEAR", None)
        else:
            os.environ["VAERS_YEAR"] = previous_year
        if previous_as_of is None:
            os.environ.pop("VAERS_SNAPSHOT_AS_OF", None)
        else:
            os.environ["VAERS_SNAPSHOT_AS_OF"] = previous_as_of


if __name__ == "__main__":
    app()
