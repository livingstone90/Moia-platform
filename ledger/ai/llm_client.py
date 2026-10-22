"""Minimal client for any OpenAI-compatible chat server.

Works with open-source model servers such as Ollama (http://localhost:11434/v1)
and vLLM (http://localhost:8000/v1), so open models like Qwen3 and Qwen3-VL can
be swapped in without code changes.
"""
from __future__ import annotations

import base64
import json
import re

import httpx


class LLMError(RuntimeError):
    pass


def parse_json(text: str) -> dict:
    """Parse a JSON object from a model reply, tolerating ``` fences, <think> blocks or stray prose."""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    cleaned = re.sub(r"```(?:json)?", "", cleaned).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < 0:
        raise LLMError("No JSON object in model reply")
    try:
        return json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise LLMError(f"Invalid JSON from model: {exc}") from exc


class OpenAICompatibleClient:
    def __init__(self, base_url: str, api_key: str = "not-needed", timeout: float = 120, transport=None):
        self.base_url = base_url.rstrip("/")
        self.http = httpx.Client(timeout=timeout, transport=transport,
                                 headers={"Authorization": f"Bearer {api_key}"})

    def ping(self) -> tuple[bool, str]:
        try:
            r = self.http.get(f"{self.base_url}/models", timeout=3)
            r.raise_for_status()
            ids = [m.get("id") for m in r.json().get("data", [])]
            return True, f"server up; models: {', '.join(i for i in ids if i)[:200]}"
        except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
            return False, f"model server not reachable at {self.base_url} ({exc.__class__.__name__})"

    def chat_json(self, model: str, prompt: str, image: bytes | None = None, media_type: str = "image/png") -> dict:
        content: list[dict] = [{"type": "text", "text": prompt}]
        if image is not None:
            b64 = base64.b64encode(image).decode()
            content.insert(0, {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{b64}"}})
        body = {"model": model, "temperature": 0, "messages": [{"role": "user", "content": content}],
                "response_format": {"type": "json_object"}}
        try:
            r = self.http.post(f"{self.base_url}/chat/completions", json=body)
            if r.status_code == 400:            # some servers reject response_format; retry without it
                body.pop("response_format")
                r = self.http.post(f"{self.base_url}/chat/completions", json=body)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Model server error: {exc}") from exc
        text = r.json()["choices"][0]["message"]["content"] or ""
        return parse_json(text)
