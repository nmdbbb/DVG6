"""Request assignments to the currently published symptom clusters."""

import os

import httpx
from fastapi import HTTPException
from sqlalchemy import Connection

from api.schemas.symptom_clusters import ClusterPrediction, ClusterPredictionRequest
from api.services.symptom_clusters import artifact, cluster_key


def predict_cluster(conn: Connection, request: ClusterPredictionRequest) -> ClusterPrediction:
    endpoint = os.environ.get("VAERS_CLUSTER_WORKER_URL", "").rstrip("/")
    token = os.environ.get("VAERS_CLUSTER_WORKER_TOKEN")
    if not endpoint or not token:
        raise HTTPException(503, "Chưa cấu hình worker dự đoán cụm triệu chứng.")

    published = artifact(conn)
    version = published["version"]
    try:
        response = httpx.post(
            f"{endpoint}/predict",
            json={**request.model_dump(), "version": version},
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(30, connect=3),
            trust_env=False,
        )
        if response.status_code == 409:
            raise HTTPException(409, "Phiên bản worker không khớp kết quả phân cụm trên dashboard.")
        if response.status_code == 503:
            raise HTTPException(503, "Worker phân cụm đang bận. Hãy thử lại.")
        response.raise_for_status()
        prediction = ClusterPrediction.model_validate(response.json())
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "Worker phân cụm không phản hồi kịp.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "Không nhận được kết quả hợp lệ từ worker phân cụm.") from exc

    if prediction.version != version:
        raise HTTPException(409, "Phiên bản worker không khớp kết quả phân cụm trên dashboard.")
    if prediction.status == "assigned":
        number = prediction.cluster_number
        if number is None or not any(row[1] == number for row in published["assignments"]):
            raise HTTPException(502, "Worker trả về cụm ngoài phiên bản đang phục vụ.")
        prediction.cluster_id = cluster_key(version, number)
    return prediction
