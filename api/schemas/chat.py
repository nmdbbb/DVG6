from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from api.chat.config import MAX_MESSAGE_CHARS, MAX_MESSAGES, MAX_TOTAL_CHARS


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)

    @field_validator("content")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Nội dung tin nhắn không được để trống.")
        return v


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(
        min_length=1,
        max_length=MAX_MESSAGES,
        description="Toàn bộ lịch sử hội thoại do client giữ; tin cuối phải là của user. Server không lưu.",
    )

    @model_validator(mode="after")
    def _check(self) -> ChatRequest:
        if self.messages[-1].role != "user":
            raise ValueError("Tin nhắn cuối phải là của người dùng.")
        if sum(len(m.content) for m in self.messages) > MAX_TOTAL_CHARS:
            raise ValueError(
                f"Hội thoại quá dài (tối đa {MAX_TOTAL_CHARS} ký tự). Hãy xóa hội thoại."
            )
        return self


class ToolCallRecord(BaseModel):
    name: str = Field(description="Tên công cụ đã gọi.")
    args: dict[str, Any] = Field(description="Tham số đã được kiểm tra.")
    source: str | None = Field(description="Nguồn dữ liệu (bác sĩ chỉ thấy nhãn chung).")
    as_of: datetime | None = Field(description="Thời điểm dữ liệu được nạp.")
    n: int | None = Field(description="Số báo cáo (mẫu số) hoặc số dòng của kết quả.")


class ChatResponse(BaseModel):
    answer: str
    tool_calls: list[ToolCallRecord]
