"""Cấu hình trợ lý chat, chỉ đọc từ biến môi trường của server (không bao giờ gửi xuống trình duyệt)."""

from __future__ import annotations

import os
from dataclasses import dataclass

MAX_TOOL_ROUNDS = 5
MAX_MESSAGES = 20
MAX_MESSAGE_CHARS = 2000
MAX_TOTAL_CHARS = 8000
RATE_LIMIT_PER_MINUTE = 20


class LLMNotConfigured(Exception):
    """Thiếu cấu hình LLM (provider lạ, thiếu API key, thiếu SDK)."""


class LLMUnavailable(Exception):
    """Đã cấu hình nhưng không gọi được dịch vụ mô hình."""


class LLMTimeout(Exception):
    """Quá thời gian chờ tổng cho một lượt hỏi."""


@dataclass(frozen=True)
class ChatConfig:
    provider: str
    ollama_url: str
    ollama_model: str
    anthropic_api_key: str
    anthropic_model: str
    timeout_seconds: float


def load_config() -> ChatConfig:
    """Đọc lại mỗi lần gọi để đổi .env (hoặc monkeypatch trong test) có hiệu lực ngay."""
    e = os.environ.get
    return ChatConfig(
        provider=(e("LLM_PROVIDER") or "ollama").strip().lower(),
        ollama_url=(e("OLLAMA_URL") or "http://host.docker.internal:11434").strip().rstrip("/"),
        ollama_model=(e("OLLAMA_MODEL") or "qwen2.5:7b-instruct").strip(),
        anthropic_api_key=(e("ANTHROPIC_API_KEY") or "").strip(),
        anthropic_model=(e("ANTHROPIC_MODEL") or "claude-sonnet-5-5").strip(),
        timeout_seconds=float(e("CHAT_TIMEOUT_SECONDS") or 120),
    )
