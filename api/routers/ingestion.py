"""Admin-controlled ingestion runner for the local warehouse."""

from __future__ import annotations

import json
import logging
import os
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Connection, text

from api.deps import get_conn, require_role
from api.routers.processing import transform_is_running
from api.schemas.common import envelope
from common.db import assert_local
from ingestion import loader, registry
from ingestion.base import SourceMode
from ingestion.sources.vaers import DEFAULT_MANIFEST

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/ingestion", tags=["ingestion"], dependencies=[Depends(require_role("admin"))]
)

CONNECTOR_LABELS = {
    "openfda": "Thành phần thuốc openFDA",
    "vaers_data": "Báo cáo VAERS",
    "vaers_symptoms": "Triệu chứng VAERS",
    "vaers_vax": "Vắc xin VAERS",
}
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ingestion")
_job_lock = Lock()
_active_job: Future | None = None


class IngestionRequest(BaseModel):
    connector: Literal["openfda", "vaers_data", "vaers_symptoms", "vaers_vax"]
    mode: Literal["live", "mock"] = "live"
    year: int | None = Field(default=None, ge=1990, le=2100)
    snapshot_as_of: date | None = None


def _manifest_path() -> Path:
    return Path(os.environ.get("VAERS_MANIFEST", str(DEFAULT_MANIFEST)))


def _datasets() -> list[dict]:
    try:
        manifest = json.loads(_manifest_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(503, f"Could not read the VAERS snapshot manifest: {exc}") from exc
    return manifest.get("datasets", [manifest])


@router.get("/options")
def options():
    datasets = _datasets()
    snapshots = [
        {
            "year": int(row["year"]),
            "snapshot_as_of": row.get("snapshot_as_of"),
            "local_file_available": (_manifest_path().parents[2] / row["path"]).is_file(),
        }
        for row in datasets
    ]
    snapshots.sort(key=lambda row: (row["year"], row["snapshot_as_of"] or ""), reverse=True)
    connectors = [{"name": name, "label": label} for name, label in CONNECTOR_LABELS.items()]
    return envelope(
        {"connectors": connectors, "vaers_snapshots": snapshots},
        "ingestion registry and VAERS manifest",
    )


def _run_ingestion(
    connector_name: str, mode: SourceMode, year: int | None, snapshot_as_of: date | None
) -> None:
    global _active_job
    try:
        cls = registry.SOURCES[connector_name]
        if connector_name.startswith("vaers_"):
            connector = cls(
                year=year, snapshot_as_of=snapshot_as_of.isoformat() if snapshot_as_of else None
            )
        else:
            connector = cls()
        logger.info("Starting ingestion connector=%s mode=%s", connector_name, mode)
        loader.run(connector, mode=mode)
        logger.info("Finished ingestion connector=%s mode=%s", connector_name, mode)
    except Exception:
        # loader.run records failed batches before re-raising. Keep details in the
        # service log; the UI reads the associated batch status from meta.
        logger.exception("Ingestion failed for connector=%s", connector_name)
    finally:
        with _job_lock:
            _active_job = None


@router.post("/run", status_code=202)
def start_ingestion(body: IngestionRequest, conn: Connection = Depends(get_conn)):
    global _active_job
    if os.environ.get("API_DATABASE_URL", "").strip():
        raise HTTPException(409, "Ingestion is enabled only for the local PostgreSQL warehouse.")
    if transform_is_running():
        raise HTTPException(409, "Wait for the active transform before starting ingestion.")
    try:
        assert_local("dashboard ingestion")
    except SystemExit as exc:
        raise HTTPException(409, str(exc)) from exc

    year = body.year
    snapshot_as_of = body.snapshot_as_of
    if body.connector.startswith("vaers_"):
        if year is None:
            raise HTTPException(422, "Choose a VAERS dataset year before starting ingestion.")
        matching = [row for row in _datasets() if int(row["year"]) == year]
        if snapshot_as_of:
            matching = [
                row for row in matching if row.get("snapshot_as_of") == snapshot_as_of.isoformat()
            ]
        elif matching:
            dated = [row for row in matching if row.get("snapshot_as_of")]
            matching = (
                [max(dated, key=lambda row: row["snapshot_as_of"])] if dated else matching[:1]
            )
        if len(matching) != 1:
            raise HTTPException(422, f"No unique VAERS snapshot registered for year {year}.")
        snapshot_as_of = (
            date.fromisoformat(matching[0]["snapshot_as_of"])
            if matching[0].get("snapshot_as_of")
            else None
        )
        if (
            body.mode == "live"
            and not (_manifest_path().parents[2] / matching[0]["path"]).is_file()
        ):
            raise HTTPException(
                422, "The selected VAERS ZIP is not available in local landing storage."
            )
    elif year is not None or snapshot_as_of is not None:
        raise HTTPException(
            422, "Year and snapshot metadata are accepted only for VAERS connectors."
        )

    with _job_lock:
        if _active_job is not None and not _active_job.done():
            raise HTTPException(
                409, "An ingestion job is already running. Wait for it to finish first."
            )
        running = conn.execute(
            text("select count(*) from meta.ingestion_batch where status = 'running'")
        ).scalar_one()
        if running:
            raise HTTPException(409, "The warehouse already has a running ingestion batch.")
        _active_job = _executor.submit(
            _run_ingestion, body.connector, body.mode, year, snapshot_as_of
        )

    return envelope(
        {"accepted": True, "connector": body.connector, "mode": body.mode},
        "ingestion runner",
    )
