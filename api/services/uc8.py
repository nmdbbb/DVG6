"""Read-only serving of the UC8 model and its precomputed cohort predictions."""

import json
import os
from dataclasses import dataclass, replace
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import HTTPException
from sqlalchemy import Connection, text

from api.cache import cached
from api.services.query import Filters, latest_as_of, predicates, where_sql
from api.services.signals import warehouse_version

SNAPSHOT_DIR = Path(os.environ.get("VAERS_UC8_DIR", Path(__file__).resolve().parents[1] / ".uc8"))


@dataclass(frozen=True)
class UC8Snapshot:
    metadata: dict
    arrays: dict

    @property
    def keys(self):
        return self.arrays["report_key"]

    def positions(self, keys):
        size = len(self.keys)
        keys = np.asarray(keys, dtype=np.int64)
        indices = np.searchsorted(self.keys, keys)
        if np.any(indices == size) or np.any(self.keys[indices] != keys):
            raise HTTPException(409, "Mã báo cáo trong kho đã thay đổi. Cần cập nhật kết quả UC8.")
        return indices

    def flags_for(self, report_keys):
        masks = self.arrays["outcome_mask"][self.positions(report_keys)]
        return [
            [flag for bit, flag in enumerate(self.metadata["outcomes"]) if int(mask) & (1 << bit)]
            for mask in masks
        ]

    def serious_keys(self, f: Filters) -> list[int]:
        if f.severity == "other":
            return []
        return self.keys[_date_mask(self, f) & (self.arrays["outcome_mask"] != 0)].tolist()


@lru_cache(maxsize=4)
def _read(path: Path, metadata_mtime: int, arrays_mtime: int) -> UC8Snapshot:
    with path.open() as source:
        metadata = json.load(source)
    with np.load(path.with_suffix(".npz"), allow_pickle=False) as source:
        arrays = {key: source[key] for key in source.files}
    return UC8Snapshot(metadata, arrays)


def _verify_warehouse(conn: Connection, artifact: UC8Snapshot) -> None:
    row = (
        conn.execute(
            text(
                """
        select count(*) as reports, array_agg(distinct batch_id::text order by batch_id::text) as batches
        from analytics.mart_report where recvdate between :start and :end
    """
            ),
            {"start": artifact.metadata["start"], "end": artifact.metadata["end"]},
        )
        .mappings()
        .one()
    )
    if (
        row["reports"] != artifact.metadata["reports"]
        or row["batches"] != artifact.metadata["source_batches"]
    ):
        raise HTTPException(
            409, "Kho VAERS đã thay đổi. Cần cập nhật kết quả UC8 theo phiên bản kho mới."
        )


def released_version(conn: Connection) -> str | None:
    if not conn.exec_driver_sql("select to_regclass('ops.uc8_release') is not null").scalar_one():
        return None
    return conn.exec_driver_sql(
        "select to_version from ops.uc8_release order by release_id desc limit 1"
    ).scalar()


def load(conn: Connection, version: str | None = None) -> UC8Snapshot:
    explicit = version is not None
    version = version if explicit else released_version(conn)
    if version and (len(version) != 16 or any(c not in "0123456789abcdef" for c in version)):
        raise HTTPException(422, "Phiên bản UC8 không hợp lệ.")
    path = SNAPSHOT_DIR / (f"{version}.json" if version else "current.json")
    try:
        path = path.resolve(strict=True)
        artifact = _read(path, path.stat().st_mtime_ns, path.with_suffix(".npz").stat().st_mtime_ns)
    except FileNotFoundError:
        raise HTTPException(
            404 if explicit else 503, "Chưa có kết quả UC8 cho phiên bản này."
        ) from None
    cached(
        "uc8-snapshot-check",
        {"version": artifact.metadata["version"], "warehouse": warehouse_version(conn)},
        latest_as_of(conn),
        lambda: _verify_warehouse(conn, artifact),
    )
    return artifact


def _date_mask(artifact: UC8Snapshot, f: Filters):
    dates = artifact.arrays["day"]
    return (dates >= np.datetime64(f.recv_from or artifact.metadata["start"])) & (
        dates <= np.datetime64(f.recv_to or artifact.metadata["end"])
    )


def _scope_indices(conn: Connection, artifact: UC8Snapshot, f: Filters):
    filters = replace(f, severity=None)
    if filters.without_range().unfiltered:
        indices = np.flatnonzero(_date_mask(artifact, f))
    else:
        scoped = replace(
            filters,
            recv_from=max(f.recv_from or date.min, date.fromisoformat(artifact.metadata["start"])),
            recv_to=min(f.recv_to or date.max, date.fromisoformat(artifact.metadata["end"])),
        )
        clauses, params = predicates(scoped, "r", symptom_filters_cohort=True)
        keys = conn.execute(
            text(f"select r.report_key from analytics.mart_report r{where_sql(clauses)}"), params
        ).scalars()
        indices = artifact.positions(np.fromiter(keys, dtype=np.int64))
    if f.severity:
        flagged = artifact.arrays["outcome_mask"][indices] != 0
        indices = indices[flagged if f.severity == "serious" else ~flagged]
    return indices


def summarize(conn: Connection, artifact: UC8Snapshot, f: Filters) -> dict:
    meta = artifact.metadata
    indices = _scope_indices(conn, artifact, f)
    masks = artifact.arrays["outcome_mask"][indices]
    positive = masks != 0
    flags = [
        {"flag": flag, "reports": int(np.count_nonzero(masks & (1 << bit)))}
        for bit, flag in enumerate(meta["outcomes"])
    ]
    groups = {}
    for name, labels in meta["groups"].items():
        codes = artifact.arrays[name][indices]
        total = np.bincount(codes, minlength=len(labels))
        serious = np.bincount(codes[positive], minlength=len(labels))
        groups[name] = [
            {"label": label, "reports": int(total[i]), "serious": int(serious[i])}
            for i, label in enumerate(labels)
            if total[i]
        ]

    test = meta["splits"]["test"]
    days = artifact.arrays["day"][indices]
    held = (days >= np.datetime64(test["first_received"])) & (
        days <= np.datetime64(test["last_received"])
    )
    actual = positive[held]
    predicted = artifact.arrays["predicted"][indices][held]
    confusion = {
        "tp": int((actual & predicted).sum()),
        "fn": int((actual & ~predicted).sum()),
        "fp": int((~actual & predicted).sum()),
        "tn": int((~actual & ~predicted).sum()),
    }
    return {
        "version": meta["version"],
        "start": f.recv_from or meta["start"],
        "end": f.recv_to or meta["end"],
        "source_start": meta["start"],
        "source_end": meta["end"],
        "threshold": meta["threshold"],
        "reports": len(indices),
        "serious": int(positive.sum()),
        "flags": flags,
        "groups": groups,
        "odds_ratios": meta["odds_ratios"],
        "train_reports": meta["splits"]["train"]["reports"],
        "validation_reports": meta["splits"]["validation"]["reports"],
        "test": {**test, "serious": test["positive"]},
        "filtered_test": confusion,
    }
