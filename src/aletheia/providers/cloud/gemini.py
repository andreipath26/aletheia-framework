"""Google Gemini cloud provider adapter."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class GeminiProvider(BaseProvider):
    """Adapter for Google Gemini REST API."""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "https://generativelanguage.googleapis.com",
        supported_models: list[str] | None = None,
        timeout: float = 60.0,
        max_retries: int = 3,
    ) -> None:
        super().__init__(
            provider_id="gemini",
            base_url=base_url,
            is_local=False,
            supported_models=supported_models or ["gemini-1.5-flash", "gemini-1.5-pro", "gemini-2.0-flash-exp"],
        )
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries

    def is_available(self) -> bool:
        return bool(self.api_key and self.api_key.strip())

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str = "gemini-1.5-flash",
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        if not self.api_key:
            raise PermissionError("API key missing for Google Gemini provider")

        encoded_key = urllib.parse.quote(self.api_key)
        url = f"{self.base_url}/v1beta/models/{model}:generateContent?key={encoded_key}"

        system_instruction: dict[str, Any] | None = None
        contents: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                system_instruction = {"parts": [{"text": msg.content}]}
            else:
                # In Gemini API, roles are 'user' and 'model'
                gemini_role = "model" if msg.role == "assistant" else "user"
                contents.append({
                    "role": gemini_role,
                    "parts": [{"text": msg.content}],
                })

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if system_instruction:
            payload["systemInstruction"] = system_instruction
        if max_tokens:
            payload["generationConfig"]["maxOutputTokens"] = max_tokens

        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}

        for attempt in range(self.max_retries):
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    res_json = json.loads(resp.read().decode("utf-8"))
                    candidates = res_json.get("candidates", [])
                    content = ""
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        content = "".join(part.get("text", "") for part in parts)
                    usage = res_json.get("usageMetadata", {})
                    return CompletionResponse(
                        model=model,
                        content=content,
                        provider_id=self.provider_id,
                        is_local=False,
                        raw_response=res_json,
                        prompt_tokens=usage.get("promptTokenCount"),
                        completion_tokens=usage.get("candidatesTokenCount"),
                    )
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                if e.code in (400, 401, 403):
                    raise PermissionError(f"Gemini auth/request error ({e.code}): {err_body}") from e
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Gemini HTTP error ({e.code}): {err_body}") from e
                time.sleep(0.5 * (2**attempt))
            except Exception as e:
                if attempt == self.max_retries - 1:
                    raise ConnectionError(f"Gemini request error: {e}") from e
                time.sleep(0.5 * (2**attempt))

        raise ConnectionError("Gemini failed after retries")
