"""Score a report against the exact UC8 version serving the dashboard."""

import math
import os

import httpx
from fastapi import HTTPException
from sqlalchemy import Connection

from api.schemas.uc8 import UC8Prediction, UC8PredictionRequest
from api.services import uc8


def predict_uc8(conn: Connection, body: UC8PredictionRequest) -> UC8Prediction:
    endpoint = os.environ.get("VAERS_UC8_WORKER_URL", "").rstrip("/")
    token = os.environ.get("VAERS_UC8_WORKER_TOKEN")
    if not endpoint or not token:
        raise HTTPException(503, "Chưa cấu hình worker Logistic Regression UC8.")

    model = uc8.load(conn).metadata
    version = model["version"]
    try:
        reply = httpx.post(
            f"{endpoint}/predict",
            json={**body.model_dump(), "version": version},
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(15, connect=3),
            trust_env=False,
        )
        if reply.status_code == 409:
            raise HTTPException(409, "Worker UC8 chưa sẵn sàng cho phiên bản đang phục vụ.")
        if reply.status_code == 422:
            detail = reply.json().get("detail")
            if isinstance(detail, str):
                raise HTTPException(422, detail)
        reply.raise_for_status()
        prediction = UC8Prediction.model_validate(reply.json())
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Worker Logistic Regression UC8 không phản hồi kịp.") from exc
    except (ValueError, httpx.HTTPError) as exc:
        raise HTTPException(502, "Không nhận được kết quả hợp lệ từ worker Logistic Regression UC8.") from exc

    if prediction.version != version or not math.isclose(
        prediction.threshold, model["threshold"], rel_tol=0, abs_tol=1e-12
    ):
        raise HTTPException(409, "Phiên bản hoặc ngưỡng worker UC8 không khớp dashboard.")
    if prediction.predicted_serious_flag != (prediction.score >= prediction.threshold):
        raise HTTPException(502, "Điểm UC8 không khớp nhãn dự đoán.")
    return prediction
