"""Số trong câu trả lời theo cách viết Việt Nam (56.904; 5,3%): sửa các số kiểu Anh còn sót lại mà mô hình chép từ kết quả công cụ.

Chỉ đổi những số THỰC SỰ có trong kết quả công cụ (và dạng "x.y%"), để không làm hỏng số khác (năm, mã, số trích nguyên văn).
"""

from __future__ import annotations

import re
from typing import Any

MIN_THOUSANDS = 1000


def collect_numbers(payload: Any, ints: set[int] | None = None, floats: set[str] | None = None):
    """Gom số nguyên (>= 1000) và số thập phân 1 đến 2 chữ số từ cấu trúc kết quả công cụ."""
    ints = set() if ints is None else ints
    floats = set() if floats is None else floats
    if isinstance(payload, bool):
        return ints, floats
    if isinstance(payload, int):
        if abs(payload) >= MIN_THOUSANDS:
            ints.add(abs(payload))
    elif isinstance(payload, float):
        if payload == int(payload) and abs(payload) >= MIN_THOUSANDS:
            ints.add(int(abs(payload)))
        else:
            text = f"{abs(payload):.3f}".rstrip("0")
            if re.fullmatch(
                r"\d+\.\d{1,2}", text
            ):  # 3 chữ số thập phân dễ nhầm với dấu nghìn: bỏ qua
                floats.add(text)
    elif isinstance(payload, dict):
        for v in payload.values():
            collect_numbers(v, ints, floats)
    elif isinstance(payload, list):
        for v in payload:
            collect_numbers(v, ints, floats)
    return ints, floats


def localize(answer: str, ints: set[int], floats: set[str]) -> str:
    def thousands(m: re.Match[str]) -> str:
        value = int(m.group(0).replace(",", ""))
        return f"{value:,}".replace(",", ".") if value in ints else m.group(0)

    # 56,904 -> 56.904 (chỉ khi 56904 có trong kết quả công cụ)
    answer = re.sub(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d,])", thousands, answer)

    def decimal(m: re.Match[str]) -> str:
        return m.group(0).replace(".", ",") if m.group(0) in floats else m.group(0)

    # 2.42 -> 2,42 (chỉ khi số đó là số thập phân trong kết quả công cụ)
    answer = re.sub(r"(?<![\d.,])\d+\.\d{1,2}(?![\d.,])", decimal, answer)
    # 5.3% -> 5,3% (dấu chấm thập phân ngay trước %)
    return re.sub(r"(?<![\d.,])(\d+)\.(\d{1,2})%", r"\1,\2%", answer)
