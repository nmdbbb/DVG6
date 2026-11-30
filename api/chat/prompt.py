"""Nạp system prompt tiếng Việt từ system_prompt_vi.md (phần chung + phần riêng của vai trò)."""

from __future__ import annotations

import re
from pathlib import Path

from api.schemas.auth import Role

PROMPT_FILE = Path(__file__).with_name("system_prompt_vi.md")


def _sections() -> dict[str, str]:
    parts = re.split(r"^=== (\w+) ===\s*$", PROMPT_FILE.read_text(encoding="utf-8"), flags=re.M)
    sections = {"base": parts[0].strip()}
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        sections[name] = body.strip()
    return sections


def system_prompt(role: Role) -> str:
    s = _sections()
    return f"{s['base']}\n\n{s[role]}"
