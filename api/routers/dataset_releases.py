"""Phiên bản dữ liệu bác sĩ có thể chọn (xem api/dataset_release.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from api import dataset_release, model_store
from api.deps import engine, require_role
from api.schemas.common import envelope

router = APIRouter(
    prefix="/dataset-releases",
    tags=["dataset-releases"],
    dependencies=[Depends(require_role("doctor", "admin"))],
)


@router.get("")
def list_releases():
    """`latest` là bản mới nhất admin đã phát hành; `serving` là bản request này đang đọc."""
    items = dataset_release.releases(engine)
    return envelope(
        {
            "latest": items[0].version if items else None,
            "serving": dataset_release.current_version(),
            "releases": [
                {
                    "version": r.version,
                    "status": r.status,
                    "created_at": r.created_at,
                    "record_count": r.record_count,
                    "quality_pct": r.quality_pct,
                }
                for r in items
            ],
        },
        "meta.dataset_release",
    )


model_router = APIRouter(
    prefix="/model-releases",
    tags=["dataset-releases"],
    dependencies=[Depends(require_role("doctor", "admin"))],
)


@model_router.get("")
def list_model_releases():
    """Mỗi mô hình: bản đang công bố và các bản đã công bố trước đó còn dùng được (bác sĩ chọn dùng tiếp)."""
    return envelope({kind: model_store.releases(kind) for kind in model_store.KINDS}, "models/")
