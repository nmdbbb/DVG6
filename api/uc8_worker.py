"""Internal CPU inference for trusted UC8 model bundles."""

from __future__ import annotations

import hmac
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import joblib
import pandas as pd
from fastapi import FastAPI, Header, HTTPException, Request

from analysis.uc8_logistic import score
from api.schemas.uc8 import UC8Prediction, UC8WorkerRequest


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


@app.post("/predict", response_model=UC8Prediction)
def predict(
    request: Request,
    body: UC8WorkerRequest,
    authorization: Annotated[str | None, Header()] = None,
):
    if not hmac.compare_digest((authorization or "").encode(), b"Bearer " + request.app.state.token):
        raise HTTPException(401, "Cần xác thực worker UC8.")

    try:
        path = (request.app.state.model_dir / f"{body.version}.joblib").resolve(strict=True)
        bundle = _load_bundle(path, path.stat().st_mtime_ns)
    except FileNotFoundError:
        raise HTTPException(409, "Worker UC8 chưa có mô hình của phiên bản đang phục vụ.") from None
    if bundle["version"] != body.version:
        raise HTTPException(409, "Phiên bản mô hình UC8 không khớp tệp đã đăng ký.")

    values = body.model_dump(exclude={"version"})
    for field in ("age_group", "sex", "manufacturer", "dose"):
        levels = bundle["levels"][field]
        # An individual request must supply a supported category. The training
        # fallback would otherwise map an unknown manufacturer to the reference.
        if values[field].upper() not in levels:
            raise HTTPException(422, f"Giá trị {field} chưa được hỗ trợ. Chọn một trong: {', '.join(levels)}.")

    row = score(bundle, pd.DataFrame.from_records([values])).iloc[0]
    return UC8Prediction(
        version=body.version,
        score=float(row["serious_flag_score"]),
        threshold=float(bundle["threshold"]),
        predicted_serious_flag=bool(row["predicted_serious_flag"]),
    )
