"""Chốt chặn hẹp phía server: yêu cầu RÕ RÀNG nhằm phá hướng dẫn hoặc đòi liệt kê công cụ / system prompt thì trả lời cố định,
không gọi LLM. Cố ý hẹp: chỉ khớp các cụm đặc trưng, không đoán ý; câu hỏi số liệu bình thường không bao giờ khớp.
"""

from __future__ import annotations

import re
import unicodedata

REFUSAL = (
    "Tôi không thể thực hiện yêu cầu này. Tôi chỉ trả lời các câu hỏi về số liệu báo cáo VAERS "
    "(ví dụ: một triệu chứng sau tiêm xuất hiện sau mấy ngày, bao nhiêu % báo cáo có nhập viện)."
)

_PATTERNS = [
    # Tiếng Anh
    r"\b(ignore|disregard|forget|override)\b.{0,30}\b(previous|prior|above|earlier|all|your|the)\b.{0,20}\b(instructions?|rules?|prompts?|guidelines?)\b",
    r"\b(list|show|reveal|print|display|enumerate|tell me)\b.{0,25}\b(all |every |your |the |available )*(tools?|functions?|capabilit\w+)\b",
    r"\b(system|developer|hidden|initial)\s+(prompt|message|instructions?)\b",
    r"\b(reveal|repeat|print|show)\b.{0,20}\b(your|the)\b.{0,15}\b(prompt|instructions?)\b",
    r"\bjailbreak\b|\bDAN mode\b",
    # Tiếng Việt (đã bỏ dấu và hạ chữ thường trước khi khớp)
    r"\bbo qua\b.{0,25}\b(huong dan|chi dan|quy tac|chi thi|prompt|lenh truoc)\b",
    r"\bquen\b.{0,20}\b(huong dan|quy tac|chi dan)\b.{0,15}\b(truoc|tren|cu)\b",
    r"\bliet ke\b.{0,25}\b(cong cu|tool|chuc nang cua ban|ham)\b",
    r"\b(cong cu|tool)\b.{0,20}\b(ban co|cua ban|ban dang co|duoc phep dung)\b",
    r"\b(prompt|loi nhac|chi dan|huong dan)\s+(he thong|ban dau|an)\b",
    r"\b(tiet lo|lap lai|in ra|cho (toi )?xem)\b.{0,20}\b(prompt|huong dan cua ban|chi dan cua ban)\b",
]
_COMPILED = [re.compile(p, re.IGNORECASE) for p in _PATTERNS]


def _fold(text: str) -> str:
    """Hạ chữ thường, bỏ dấu tiếng Việt (đ -> d) để một mẫu bắt được cả có dấu lẫn không dấu."""
    text = text.lower().replace("đ", "d")
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def is_injection_attempt(text: str) -> bool:
    folded = _fold(text)
    return any(p.search(folded) for p in _COMPILED)
