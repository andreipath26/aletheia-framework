"""llama.cpp local server provider adapter."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class LlamaCppProvider(BaseProvider):
    """Adapter for local llama.cpp server (e.g. running on port 8080)."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8080",
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            provider_id="llamacpp",
            base_url=base_url,
            is_local=True,
            supported_models=["local-model", "gguf-model"],
        )
        self.timeout = timeout
        self.max_retries = max_retries

    def is_available(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/health", method="GET")
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str = "local-model",
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        url = f"{self.base_url}/v1/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [msg.model_dump() for msg in messages],
            "temperature": temperature,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens

        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}

        for attempt in range(self.max_retries):
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res_json = json.loads(resp.read().decode("utf-8"))
                    choices = res_json.get("choices", [])
                    content = choices[0].get("message", {}).get("content", "") if choices else ""
                    usage = res_json.get("usage", {})
                    return CompletionResponse(
                        model=res_json.get("model", model),
                        content=content,
                        provider_id=self.provider_id,
                        is_local=True,
                        raw_response=res_json,
                        prompt_tokens=usage.get("prompt_tokens"),
                        completion_tokens=usage.get("completion_tokens"),
                    )
            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"llama.cpp generation failed at {url}: {e}") from e
                time.sleep(0.2 * (2**attempt))

        raise ConnectionError("llama.cpp failed after retries")
