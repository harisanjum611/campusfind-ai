"""Optional external LLM adapter (disabled unless LLM_PROVIDER and LLM_API_KEY are set).

Supports any OpenAI-compatible Chat Completions endpoint using only the standard
library, so no extra dependency is required. Example ``.env``:

    LLM_PROVIDER=openai
    LLM_API_KEY=...            # never commit this
    LLM_MODEL=gpt-4o-mini
    LLM_BASE_URL=https://api.openai.com/v1
"""
from __future__ import annotations

import json
import os
import urllib.request


class OpenAICompatibleProvider:
    def __init__(self, api_key: str, model: str, base_url: str = "https://api.openai.com/v1", timeout: int = 15):
        self.api_key, self.model, self.base_url, self.timeout = api_key, model, base_url.rstrip("/"), timeout

    def complete(self, system: str, user: str) -> str:
        body = json.dumps({
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": 400,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=body, method="POST",
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 (configured URL)
            data = json.loads(resp.read().decode())
        return data["choices"][0]["message"]["content"]


def build_provider(config):
    provider = (config.get("LLM_PROVIDER") or "").lower()
    key = config.get("LLM_API_KEY")
    if not provider or not key:
        return None
    if provider in ("openai", "openai_compatible"):
        return OpenAICompatibleProvider(
            key, config.get("LLM_MODEL") or "gpt-4o-mini",
            os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1"),
        )
    return None
