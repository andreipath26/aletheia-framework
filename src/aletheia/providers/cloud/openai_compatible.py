"""OpenAI-compatible cloud provider adapter (supports OpenAI, DeepSeek, Mistral)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class OpenAICompatibleProvider(BaseProvider):
    """Adapter for OpenAI and OpenAI-compatible cloud APIs (DeepSeek, Mistral, etc.)."""

    def __init__(
        self,
        provider_id: str = "openai",
        api_key: str = "",
        base_url: str = "https://api.openai.com",
        supported_models: list[str] | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        default_models = supported_models or (
            ["gpt-4o", "gpt-4o-mini"]
            if provider_id == "openai"
            else ["deepseek-chat", "deepseek-reasoner"]
            if provider_id == "deepseek"
            else ["mistral-large-latest", "mistral-small-latest"]
        )
        super().__init__(
            provider_id=provider_id,
            base_url=base_url,
            is_local=False,
            supported_models=default_models,
        )
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries

    def is_available(self) -> bool:
        # Check API key presence
        return bool(self.api_key and self.api_key.strip())

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        if not self.api_key:
            raise PermissionError(f"API key missing for cloud provider '{self.provider_id}'")

        url = f"{self.base_url}/v1/chat/completions"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [msg.model_dump() for msg in messages],
            "temperature": temperature,
        }
        if max_tokens:
            payload["max_tokens"] = max_tokens

        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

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
                        is_local=False,
                        raw_response=res_json,
                        prompt_tokens=usage.get("prompt_tokens"),
                        completion_tokens=usage.get("completion_tokens"),
                    )
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                if e.code in (401, 403):
                    raise PermissionError(f"Cloud provider '{self.provider_id}' auth error ({e.code}): {err_body}") from e
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Cloud provider '{self.provider_id}' HTTP error ({e.code}): {err_body}") from e
                time.sleep(0.5 * (2**attempt))
            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Cloud provider '{self.provider_id}' request error: {e}") from e
                time.sleep(0.5 * (2**attempt))

        raise ConnectionError(f"Cloud provider '{self.provider_id}' failed after retries")
