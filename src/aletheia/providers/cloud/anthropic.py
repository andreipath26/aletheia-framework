"""Anthropic Claude cloud provider adapter."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class AnthropicProvider(BaseProvider):
    """Adapter for Anthropic Claude Messages API."""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "https://api.anthropic.com",
        supported_models: list[str] | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            provider_id="anthropic",
            base_url=base_url,
            is_local=False,
            supported_models=supported_models or ["claude-3-5-sonnet-20241022", "claude-3-5-haiku-20241022"],
        )
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries

    def is_available(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str = "claude-3-5-sonnet-20241022",
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        if not self.api_key:
            raise PermissionError("API key missing for Anthropic provider")

        url = f"{self.base_url}/v1/messages"

        # Separate system messages from user/assistant messages for Anthropic
        system_prompt = ""
        chat_messages: list[dict[str, str]] = []
        for msg in messages:
            if msg.role == "system":
                system_prompt = (system_prompt + "\n" + msg.content).strip()
            else:
                chat_messages.append({"role": msg.role, "content": msg.content})

        payload: dict[str, Any] = {
            "model": model,
            "messages": chat_messages,
            "max_tokens": max_tokens or 1024,
            "temperature": temperature,
        }
        if system_prompt:
            payload["system"] = system_prompt

        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }

        for attempt in range(self.max_retries):
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res_json = json.loads(resp.read().decode("utf-8"))
                    content_blocks = res_json.get("content", [])
                    text_parts = [
                        block.get("text", "")
                        for block in content_blocks
                        if block.get("type") == "text"
                    ]
                    content = "".join(text_parts)
                    usage = res_json.get("usage", {})
                    return CompletionResponse(
                        model=res_json.get("model", model),
                        content=content,
                        provider_id=self.provider_id,
                        is_local=False,
                        raw_response=res_json,
                        prompt_tokens=usage.get("input_tokens"),
                        completion_tokens=usage.get("output_tokens"),
                    )
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                if e.code in (401, 403):
                    raise PermissionError(f"Anthropic auth error ({e.code}): {err_body}") from e
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Anthropic HTTP error ({e.code}): {err_body}") from e
                time.sleep(0.5 * (2**attempt))
            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Anthropic request error: {e}") from e
                time.sleep(0.5 * (2**attempt))

        raise ConnectionError("Anthropic failed after retries")
