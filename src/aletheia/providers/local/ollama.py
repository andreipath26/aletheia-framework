"""Ollama local provider adapter."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class OllamaProvider(BaseProvider):
    """Adapter for local Ollama server."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            provider_id="ollama",
            base_url=base_url,
            is_local=True,
            supported_models=["llama3.1", "mistral", "phi3", "qwen2.5"],
        )
        self.timeout = timeout
        self.max_retries = max_retries

    def is_available(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/api/version", method="GET")
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str = "llama3.1",
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        url = f"{self.base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [msg.model_dump() for msg in messages],
            "options": {"temperature": temperature},
            "stream": False,
        }
        if max_tokens:
            payload["options"]["num_predict"] = max_tokens

        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}

        for attempt in range(self.max_retries):
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res_json = json.loads(resp.read().decode("utf-8"))
                    content = res_json.get("message", {}).get("content", "")
                    return CompletionResponse(
                        model=res_json.get("model", model),
                        content=content,
                        provider_id=self.provider_id,
                        is_local=True,
                        raw_response=res_json,
                        prompt_tokens=res_json.get("prompt_eval_count"),
                        completion_tokens=res_json.get("eval_count"),
                    )
            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Ollama generation failed at {url}: {e}") from e
                time.sleep(0.2 * (2**attempt))

        raise ConnectionError("Ollama failed after retries")
