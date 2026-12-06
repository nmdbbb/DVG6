"""Trợ lý hỏi đáp dữ liệu (doctor và admin): LLM chỉ được gọi các công cụ định sẵn trong api/chat/tools.py.

Server không lưu hội thoại và không ghi log nội dung tin nhắn; client giữ lịch sử và gửi lại mỗi lượt.
Giới hạn 20 tin/phút mỗi người dùng, đếm trong bộ nhớ của tiến trình (đủ cho demo một container).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException

from api.chat.config import (
    RATE_LIMIT_PER_MINUTE,
    LLMNotConfigured,
    LLMTimeout,
    LLMUnavailable,
    load_config,
)
from api.chat.guard import REFUSAL, is_injection_attempt
from api.chat.llm import LLMClient, make_client
from api.chat.loop import run_chat
from api.deps import require_role
from api.schemas.auth import CurrentUser
from api.schemas.chat import ChatRequest, ChatResponse
from api.schemas.common import Envelope, envelope

log = logging.getLogger("api.chat")

router = APIRouter(prefix="/chat", tags=["chat"])

_hits: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def reset_rate_limit() -> None:
    with _lock:
        _hits.clear()


_chat_user = require_role("doctor", "admin")


def rate_limit(user: CurrentUser = Depends(_chat_user)) -> CurrentUser:
    now = time.monotonic()
    with _lock:
        q = _hits[user.username]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= RATE_LIMIT_PER_MINUTE:
            raise HTTPException(
                429,
                f"Bạn đã gửi quá {RATE_LIMIT_PER_MINUTE} tin nhắn trong một phút. Vui lòng đợi rồi thử lại.",
                headers={"Retry-After": "30"},
            )
        q.append(now)
    return user


def get_llm_client() -> LLMClient:
    """503 kèm thông báo tiếng Việt khi chưa cấu hình LLM."""
    try:
        return make_client(load_config())
    except LLMNotConfigured as exc:
        raise HTTPException(
            503, f"Trợ lý chưa được cấu hình: {exc} Hãy báo quản trị viên kiểm tra file .env."
        ) from exc


@router.post(
    "",
    response_model=Envelope[ChatResponse],
    summary="Hỏi đáp dữ liệu bằng ngôn ngữ tự nhiên (gọi công cụ, không sinh SQL)",
    description=(
        "Client gửi toàn bộ lịch sử `messages`; server không lưu và không ghi log nội dung. Tối đa 5 lượt gọi công cụ, "
        "20 tin/phút/người dùng. 503 khi chưa cấu hình hoặc không kết nối được LLM; 504 khi quá thời gian."
    ),
)
def chat(
    body: ChatRequest,
    user: CurrentUser = Depends(rate_limit),
    llm: LLMClient = Depends(get_llm_client),
):
    cfg = load_config()
    started = time.monotonic()
    if is_injection_attempt(body.messages[-1].content):
        # Chốt chặn hẹp: không gọi LLM, không gọi công cụ. Chỉ ghi siêu dữ liệu.
        log.info("chat user=%s role=%s status=guard_refused", user.username, user.role)
        return envelope({"answer": REFUSAL, "tool_calls": []}, "chat")
    history = [{"role": m.role, "content": m.content} for m in body.messages]
    status = "ok"
    try:
        result = run_chat(llm, user.role, history, cfg.timeout_seconds)
    except LLMNotConfigured as exc:
        status = "not_configured"
        raise HTTPException(503, f"Trợ lý chưa được cấu hình: {exc}") from exc
    except LLMUnavailable as exc:
        status = "unavailable"
        raise HTTPException(
            503,
            "Trợ lý tạm thời không khả dụng: không kết nối được dịch vụ mô hình ngôn ngữ. "
            "Vui lòng thử lại sau hoặc báo quản trị viên.",
        ) from exc
    except LLMTimeout as exc:
        status = "timeout"
        raise HTTPException(
            504, "Trợ lý trả lời quá lâu. Hãy thử lại với câu hỏi ngắn hơn."
        ) from exc
    finally:
        # Chỉ ghi siêu dữ liệu, không bao giờ ghi nội dung tin nhắn, tham số công cụ hay câu trả lời.
        log.info(
            "chat user=%s role=%s status=%s messages=%d ms=%d",
            user.username,
            user.role,
            status,
            len(body.messages),
            (time.monotonic() - started) * 1000,
        )
    return envelope({"answer": result.answer, "tool_calls": result.tool_calls}, "chat")


@router.post(
    "/vaers", response_model=Envelope[ChatResponse], summary="Hỏi đáp nhanh từ số liệu VAERS"
)
def vaers_chat(body: ChatRequest, user: CurrentUser = Depends(rate_limit)):
    from api.chat.vaers_qa import answer_vaers

    message = body.messages[-1].content
    if is_injection_attempt(message):
        return envelope({"answer": REFUSAL, "tool_calls": []}, "chat")
    result = answer_vaers(user.role, message)
    return envelope({"answer": result.answer, "tool_calls": result.tool_calls}, "chat")
