"""LLMClient: một giao diện, hai provider (Ollama, Anthropic). Tin nhắn nội bộ trung lập provider:

{"role": "user", "content": str}
{"role": "assistant", "content": str, "tool_calls": [ToolCall, ...]}
{"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from api.chat.config import ChatConfig, LLMNotConfigured, LLMTimeout, LLMUnavailable


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class LLMReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)


class LLMClient(Protocol):
    def complete(
        self, system: str, messages: list[dict], tools: list[dict], timeout: float
    ) -> LLMReply: ...


class OllamaClient:
    def __init__(self, cfg: ChatConfig):
        self.url = cfg.ollama_url
        self.model = cfg.ollama_model

    @staticmethod
    def _convert(messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                out.append(
                    {
                        "role": "assistant",
                        "content": m.get("content", ""),
                        "tool_calls": [
                            {"function": {"name": c.name, "arguments": c.args}}
                            for c in m["tool_calls"]
                        ],
                    }
                )
            elif m["role"] == "tool":
                out.append({"role": "tool", "tool_name": m["name"], "content": m["content"]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def complete(
        self, system: str, messages: list[dict], tools: list[dict], timeout: float
    ) -> LLMReply:
        body: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "messages": [{"role": "system", "content": system}, *self._convert(messages)],
            "options": {"temperature": 0.2, "num_ctx": 8192},
            "keep_alive": "30m",
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=timeout)
        except httpx.TimeoutException as exc:
            raise LLMTimeout() from exc
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"Không kết nối được Ollama ({type(exc).__name__}).") from exc
        if r.status_code != 200:
            raise LLMUnavailable(f"Ollama trả mã {r.status_code}.")
        msg = r.json().get("message") or {}
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {"_raw": args}
            calls.append(ToolCall(uuid.uuid4().hex[:12], str(fn.get("name", "")), args))
        return LLMReply(text=(msg.get("content") or "").strip(), tool_calls=calls)


class AnthropicClient:
    def __init__(self, cfg: ChatConfig):
        if not cfg.anthropic_api_key:
            raise LLMNotConfigured("Thiếu ANTHROPIC_API_KEY.")
        try:
            import anthropic
        except ImportError as exc:
            raise LLMNotConfigured("Chưa cài SDK anthropic.") from exc
        self._sdk = anthropic
        self.api_key = cfg.anthropic_api_key
        self.model = cfg.anthropic_model

    @staticmethod
    def _convert(messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                blocks: list[dict] = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                blocks += [
                    {"type": "tool_use", "id": c.id, "name": c.name, "input": c.args}
                    for c in m["tool_calls"]
                ]
                out.append({"role": "assistant", "content": blocks})
            elif m["role"] == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": m["tool_call_id"],
                    "content": m["content"],
                }
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            else:
                out.append({"role": m["role"], "content": m["content"]})
        return out

    def complete(
        self, system: str, messages: list[dict], tools: list[dict], timeout: float
    ) -> LLMReply:
        sdk = self._sdk
        client = sdk.Anthropic(api_key=self.api_key, timeout=timeout, max_retries=0)
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 1500,
            "system": system,
            "messages": self._convert(messages),
        }
        if tools:
            kwargs["tools"] = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["parameters"],
                }
                for t in tools
            ]
        try:
            resp = client.messages.create(**kwargs)
        except sdk.APITimeoutError as exc:
            raise LLMTimeout() from exc
        except sdk.AuthenticationError as exc:
            raise LLMNotConfigured("ANTHROPIC_API_KEY không hợp lệ.") from exc
        except sdk.APIError as exc:
            raise LLMUnavailable(f"Dịch vụ Anthropic lỗi ({type(exc).__name__}).") from exc
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        calls = [
            ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"
        ]
        return LLMReply(text=text, tool_calls=calls)


def make_client(cfg: ChatConfig) -> LLMClient:
    if cfg.provider == "ollama":
        return OllamaClient(cfg)
    if cfg.provider == "anthropic":
        return AnthropicClient(cfg)
    raise LLMNotConfigured(f"LLM_PROVIDER không hợp lệ: {cfg.provider!r} (ollama hoặc anthropic).")
