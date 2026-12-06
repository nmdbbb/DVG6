"""Internal CPU inference for trusted UC8 model bundles."""

from __future__ import annotations

import hmac
import math
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Annotated

import joblib
import pandas as pd
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

from analysis.uc8_logistic import FEATURES, align_categories, period_features, score
from analysis.uc8_retrain import fit_from_warehouse
from api import model_store
from api.schemas.uc8 import (
    UC8BatchRequest,
    UC8BatchScores,
    UC8Coefficient,
    UC8Contribution,
    UC8ModelInfo,
    UC8Prediction,
    UC8WorkerRequest,
)


@lru_cache(maxsize=4)
def _load_bundle(path: Path, mtime_ns: int) -> dict:
    # Only load locally provisioned models from trusted training runs.
    return joblib.load(path)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    token = os.environ.get("VAERS_UC8_WORKER_TOKEN")
    if not token or len(token) < 32:
        raise RuntimeError("VAERS_UC8_WORKER_TOKEN must contain at least 32 characters.")
    app.state.token = token.encode()
    app.state.model_dir = Path(os.environ["VAERS_UC8_MODEL_DIR"]).resolve(strict=True)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def _authorize(request: Request, authorization: str | None) -> None:
    if not hmac.compare_digest(
        (authorization or "").encode(), b"Bearer " + request.app.state.token
    ):
        raise HTTPException(401, "Cần xác thực worker UC8.")


def _bundle(request: Request, version: str) -> dict:
    try:
        path = (request.app.state.model_dir / f"{version}.joblib").resolve(strict=True)
        bundle = _load_bundle(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        raise HTTPException(409, "Worker UC8 chưa có mô hình của phiên bản đang phục vụ.") from None
    if bundle["version"] != version:
        raise HTTPException(409, "Phiên bản mô hình UC8 không khớp tệp đã đăng ký.")
    return bundle


def _default_version(model_dir: Path) -> str:
    """Bản quản trị viên công bố (models/uc8/PUBLISHED), không thì bản ghim/bản mới nhất."""
    version = model_store.published("uc8", model_dir.parent)
    if not version:
        raise HTTPException(409, "Worker UC8 chưa có tệp trọng số nào.")
    return version


def _coefficients(bundle: dict) -> list[UC8Coefficient]:
    """Hệ số từng nhóm (bỏ nhóm tham chiếu), theo đúng thứ tự cột của bộ mã hóa."""
    encoder, coefficients = bundle["encoder"], bundle["coefficients"]
    rows, index = [], 1
    for column, categories, drop in zip(
        FEATURES, encoder.categories_, encoder.drop_idx_, strict=True
    ):
        reference = categories[int(drop)]
        for category in categories:
            if category == reference:
                continue
            beta = float(coefficients[index])
            rows.append(
                UC8Coefficient(
                    feature=column,
                    category=category,
                    reference=reference,
                    log_odds=beta,
                    odds_ratio=math.exp(beta),
                )
            )
            index += 1
    return rows


@app.get("/model", response_model=UC8ModelInfo)
def model(
    request: Request,
    version: str | None = None,
    authorization: Annotated[str | None, Header()] = None,
):
    """Hệ số của mô hình nạp từ tệp trọng số, ánh xạ về từng nhóm so với nhóm tham chiếu."""
    _authorize(request, authorization)
    version = version or _default_version(request.app.state.model_dir)
    if not re.fullmatch(r"[0-9a-f]{16}", version):
        raise HTTPException(422, "Phiên bản UC8 không hợp lệ.")
    bundle = _bundle(request, version)
    rows = _coefficients(bundle)
    return UC8ModelInfo(
        version=bundle["version"],
        threshold=float(bundle["threshold"]),
        intercept=float(bundle["coefficients"][0]),
        levels=bundle["levels"],
        coefficients=rows,
        density=bundle.get("density"),
    )


@app.post("/predict/batch", response_model=UC8BatchScores)
def predict_batch(
    request: Request,
    body: UC8BatchRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    """Chấm nhiều báo cáo của kho. Nhóm chưa học được gộp về "không rõ" như lúc huấn luyện."""
    _authorize(request, authorization)
    bundle = _bundle(request, body.version)
    if not body.records:
        return UC8BatchScores(version=body.version, threshold=float(bundle["threshold"]), scores=[])
    frame = pd.DataFrame.from_records([r.model_dump() for r in body.records])
    scores = score(bundle, frame)["serious_flag_score"].astype(float).tolist()
    return UC8BatchScores(version=body.version, threshold=float(bundle["threshold"]), scores=scores)


@app.post("/predict", response_model=UC8Prediction)
def predict(
    request: Request,
    body: UC8WorkerRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    _authorize(request, authorization)
    bundle = _bundle(request, body.version)

    values = body.model_dump(exclude={"version"})
    for field in ("age_group", "sex", "manufacturer", "dose"):
        levels = bundle["levels"][field]
        # An individual request must supply a supported category. The training
        # fallback would otherwise map an unknown manufacturer to the reference.
        if values[field].upper() not in levels:
            raise HTTPException(
                422, f"Giá trị {field} chưa được hỗ trợ. Chọn một trong: {', '.join(levels)}."
            )

    frame = pd.DataFrame.from_records([values])
    row = score(bundle, frame).iloc[0]
    # Nhóm mà mô hình thực sự dùng (sau khi chia khoảng ngày khởi phát, số thuật ngữ và gộp nhóm lạ).
    aligned, _ = align_categories(period_features(frame), bundle["levels"])
    by_level = {(c.feature, c.category): c for c in _coefficients(bundle)}
    references = {c.feature: c.reference for c in by_level.values()}
    contributions = []
    for feature in FEATURES:
        category = str(aligned.iloc[0][feature])
        found = by_level.get((feature, category))
        beta = found.log_odds if found else 0.0
        contributions.append(
            UC8Contribution(
                feature=feature,
                category=category,
                reference=references.get(feature, category),
                log_odds=beta,
                odds_ratio=math.exp(beta),
            )
        )
    return UC8Prediction(
        version=body.version,
        score=float(row["serious_flag_score"]),
        threshold=float(bundle["threshold"]),
        predicted_serious_flag=bool(row["predicted_serious_flag"]),
        intercept=float(bundle["coefficients"][0]),
        contributions=contributions,
    )


class TrainRequest(BaseModel):
    job: str


_train_lock = Lock()


@app.post("/train")
def train(
    request: Request,
    body: TrainRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    """Train ứng viên từ cohort mà API đã xuất vào models/jobs/<job>/ (không đổi bản đang công bố)."""
    _authorize(request, authorization)
    if not model_store.JOB_ID.fullmatch(body.job):
        raise HTTPException(422, "Mã job không hợp lệ.")
    root = request.app.state.model_dir.parent
    folder = model_store.jobs_dir(root) / body.job
    job = model_store.read_json(folder / "job.json")
    if not job or job.get("kind") != "uc8":
        raise HTTPException(404, "Không tìm thấy job UC8.")
    if not _train_lock.acquire(blocking=False):
        raise HTTPException(409, "Worker UC8 đang train một job khác.")
    try:
        model_store.pin_current("uc8", root)
        meta = fit_from_warehouse(
            folder / "cohort.csv", request.app.state.model_dir, job["start"], job["end"]
        )
        model_store.finish_job(body.job, root, state="succeeded", version=meta["version"])
        return meta
    except Exception as exc:
        model_store.finish_job(body.job, root, state="failed", error=str(exc))
        if isinstance(exc, ValueError):
            raise HTTPException(422, str(exc)) from exc
        raise
    finally:
        _train_lock.release()
