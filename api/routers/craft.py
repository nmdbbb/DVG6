"""Authenticated gateway to the private CRAFT model service."""

import os

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from api.routers.chat import rate_limit
from api.schemas.craft import CraftPrediction, CraftRequest

router = APIRouter(prefix="/craft", tags=["craft"], dependencies=[Depends(rate_limit)])


@router.post("/predict", response_model=CraftPrediction)
def predict(body: CraftRequest):
    endpoint = os.environ.get("CRAFT_MODEL_URL", "").rstrip("/")
    if not endpoint:
        raise HTTPException(503, "Chưa cấu hình dịch vụ MedGemma CRAFT.")
    try:
        response = httpx.post(f"{endpoint}/predict", json=body.model_dump(), timeout=45)
        if response.status_code == 422:
            raise HTTPException(422, response.json().get("detail", "Dữ liệu đầu vào không hợp lệ."))
        response.raise_for_status()
        return CraftPrediction.model_validate(response.json())
    except httpx.TimeoutException as exc:
        raise HTTPException(504, "MedGemma CRAFT trả lời quá lâu.") from exc
    except (httpx.HTTPError, ValidationError, ValueError) as exc:
        raise HTTPException(503, "Dịch vụ MedGemma CRAFT chưa khả dụng.") from exc
