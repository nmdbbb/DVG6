"""Mô hình hỗ trợ (quản trị): EDA lệch phân phối, train lại trên khoảng ngày mới, công bố mô hình + EDA tĩnh."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import Connection, text

from api import model_store
from api.deps import get_conn, require_role
from api.schemas.auth import CurrentUser
from api.schemas.common import Envelope, envelope
from api.services import model_drift, model_jobs
from api.services.query import Filters
from api.services.symptom_clusters import summarize
from api.services.uc8_prediction import _call

router = APIRouter(
    prefix="/admin/models", tags=["models"], dependencies=[Depends(require_role("admin"))]
)
Kind = Literal["uc8", "clusters"]
Version = Annotated[str, Query(pattern=r"^[0-9a-f]{16}$")]


class TrainIn(BaseModel):
    start: date
    end: date
    sample_size: int = Field(25_000, ge=500, le=200_000)


class PublishIn(BaseModel):
    version: str = Field(pattern=r"^[0-9a-f]{16}$")


def _window(conn: Connection, start: date | None, end: date | None) -> tuple[date, date]:
    if start and end:
        if start > end:
            raise HTTPException(422, "Ngày bắt đầu cần trước hoặc trùng ngày kết thúc.")
        return start, end
    window = model_drift.default_window(conn)
    if not window:
        raise HTTPException(404, "Kho chưa có báo cáo.")
    return start or window[0], end or window[1]


@router.get(
    "", response_model=Envelope[dict[str, Any]], summary="Các phiên bản mô hình, bản đang công bố"
)
def catalog(conn: Connection = Depends(get_conn)):
    span = conn.execute(
        text("select min(recvdate), max(recvdate) from analytics.mart_report")
    ).one()
    window = model_drift.default_window(conn)
    out: dict[str, Any] = {
        "data_min": span[0],
        "data_max": span[1],
        # Khoảng "dữ liệu mới" mặc định của EDA mô hình: 3 tháng gần nhất có dữ liệu.
        "default_window": {"start": window[0], "end": window[1]} if window else None,
    }
    for kind in model_store.KINDS:
        current = model_store.published(kind)
        out[kind] = {
            "published": current,
            "versions": [
                {**model_store.meta(kind, v), "version": v, "published": v == current}
                for v in model_store.versions(kind)
            ],
            "history": model_store.history(kind)[:20],
        }
    return envelope(out, "models/")


@router.get(
    "/jobs", response_model=Envelope[list[dict[str, Any]]], summary="Job train (mới nhất trước)"
)
def jobs():
    return envelope(model_jobs.jobs()[:50], "models/jobs/")


@router.post("/{kind}/train", response_model=Envelope[dict[str, Any]], status_code=202)
def train(
    kind: Kind,
    body: TrainIn,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
):
    """Xuất dữ liệu kho trong khoảng ngày rồi để worker train ứng viên mới. Không đổi bản đang công bố."""
    return envelope(
        model_jobs.start(kind, body.start, body.end, body.sample_size, user.username),
        "models/jobs/",
    )


@router.post("/{kind}/publish", response_model=Envelope[dict[str, Any]])
def publish(
    kind: Kind,
    body: PublishIn,
    user: Annotated[CurrentUser, Depends(require_role("admin"))],
):
    """Công bố mô hình và EDA tĩnh của tập train đi kèm; bác sĩ dùng bản này từ lần tải tiếp theo."""
    try:
        return envelope(model_store.publish(kind, body.version, user.username), "models/")
    except FileNotFoundError:
        raise HTTPException(404, "Không có tệp mô hình của phiên bản này.") from None


@router.get("/uc8/drift", response_model=Envelope[dict[str, Any]])
def uc8_drift(
    recv_from: date | None = None, recv_to: date | None = None, conn: Connection = Depends(get_conn)
):
    start, end = _window(conn, recv_from, recv_to)
    return envelope(model_drift.uc8_drift(conn, start, end), "UC8 · drift")


@router.get("/clusters/drift", response_model=Envelope[dict[str, Any]])
def clusters_drift(
    recv_from: date | None = None, recv_to: date | None = None, conn: Connection = Depends(get_conn)
):
    start, end = _window(conn, recv_from, recv_to)
    return envelope(model_drift.clusters_drift(conn, start, end), "Phân cụm · drift")


@router.get(
    "/uc8/eda",
    response_model=Envelope[dict[str, Any]],
    summary="EDA tĩnh (tập train) của một phiên bản UC8",
)
def uc8_eda(version: Version):
    return envelope(_call("GET", "/model", params={"version": version}).json(), "UC8 · EDA tĩnh")


@router.get(
    "/clusters/eda",
    response_model=Envelope[dict[str, Any]],
    summary="EDA tĩnh (mẫu train) của một bản phân cụm",
)
def clusters_eda(version: Version, conn: Connection = Depends(get_conn)):
    return envelope(summarize(conn, Filters(), None, version), "Phân cụm · EDA tĩnh")
