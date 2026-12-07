"""Vòng gọi tool: LLM -> (tool -> LLM)* với tối đa MAX_TOOL_ROUNDS lượt tool, rồi một lượt cuối không có tool.

Không lưu hội thoại và không ghi log nội dung (câu hỏi, đối số tool, kết quả, câu trả lời).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from api.chat import tools as tool_registry
from api.chat.config import MAX_TOOL_ROUNDS, LLMTimeout
from api.chat.llm import LLMClient
from api.chat.numfmt import localize
from api.chat.prompt import system_prompt
from api.schemas.auth import Role

log = logging.getLogger("api.chat")

MAX_CALLS_PER_ROUND = 4
EMPTY_ANSWER = "Xin lỗi, tôi chưa tạo được câu trả lời từ dữ liệu. Bạn thử hỏi lại cụ thể hơn."
ROUND_LIMIT_NOTE = (
    "Đã đủ số lần tra cứu cho phép. Hãy trả lời ngay bây giờ chỉ dựa trên kết quả đã có; "
    "nếu chưa đủ dữ liệu thì nói rõ phần còn thiếu."
)


def disclaimer_footer(role: Role, records: list[dict]) -> str:
    """Chân trang do server thêm (không phụ thuộc mô hình): bản chất dữ liệu + thời điểm nạp, khi câu trả lời dùng số liệu."""
    used = [r for r in records if r.get("as_of") and r["name"] in tool_registry.VAERS_REPORT_TOOLS]
    if not used:
        return ""
    as_of = max(r["as_of"] for r in used)[:10]
    day = f"{as_of[8:10]}/{as_of[5:7]}/{as_of[:4]}"
    return (
        "\n\n— Số liệu là báo cáo tự nguyện gửi vào VAERS (năm 2021), không phải tỷ lệ mắc và không chứng minh "
        f"quan hệ nhân quả. Dữ liệu nạp ngày {day}; n và mẫu số xem ở mục “Dữ liệu đã dùng”."
    )


@dataclass
class ChatResult:
    answer: str
    tool_calls: list[dict] = field(default_factory=list)
    llm_calls: int = 0
    ints: set[int] = field(default_factory=set)
    floats: set[str] = field(default_factory=set)

    def finish(self, role: Role, text: str) -> None:
        """Câu trả lời cuối: chuẩn hóa cách viết số, rồi thêm chân trang cố định."""
        text = localize(text or EMPTY_ANSWER, self.ints, self.floats)
        self.answer = text + disclaimer_footer(role, self.tool_calls)


def run_chat(llm: LLMClient, role: Role, history: list[dict], timeout_seconds: float) -> ChatResult:
    deadline = time.monotonic() + timeout_seconds
    system = system_prompt(role)
    specs = tool_registry.tools_for(role)
    messages = [dict(m) for m in history]
    result = ChatResult(answer="")

    def ask(with_tools: bool):
        remaining = deadline - time.monotonic()
        if remaining <= 1:
            raise LLMTimeout()
        result.llm_calls += 1
        return llm.complete(system, messages, specs if with_tools else [], remaining)

    for _ in range(MAX_TOOL_ROUNDS):
        reply = ask(True)
        if not reply.tool_calls:
            result.finish(role, reply.text)
            return result
        calls = reply.tool_calls[:MAX_CALLS_PER_ROUND]
        messages.append({"role": "assistant", "content": reply.text, "tool_calls": calls})
        for call in calls:
            outcome = tool_registry.execute(role, call.name, call.args)
            result.tool_calls.append(outcome.record)
            result.ints |= outcome.ints
            result.floats |= outcome.floats
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "content": outcome.content,
                }
            )
        log.info("round tools=%s", ",".join(c.name for c in calls))

    # Hết lượt tool: bắt trả lời, không cho gọi thêm tool.
    messages.append({"role": "user", "content": ROUND_LIMIT_NOTE})
    reply = ask(False)
    result.finish(role, reply.text)
    return result
