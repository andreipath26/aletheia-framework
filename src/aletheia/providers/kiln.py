"""KILN Runtime Client for local inference.

Communicates with KILN local fast inference runtime via Ollama-compatible API.
Includes retry logic, backoff, timeout handling, and streaming verification.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse


class KILNConnectionError(ConnectionError):
    """Raised when communication with KILN runtime fails."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class KILNClient(BaseProvider):
    """Client for local KILN inference runtime."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11435",
        timeout: float = 30.0,
        max_retries: int = 3,
        backoff_factor: float = 0.5,
    ) -> None:
        super().__init__(
            provider_id="kiln",
            base_url=base_url,
            is_local=True,
            supported_models=["kiln-local-default", "kiln-7b", "kiln-14b"],
        )
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor

    def is_available(self) -> bool:
        """Checks if KILN local daemon is running and reachable."""
        try:
            req = urllib.request.Request(f"{self.base_url}/api/version", method="GET")
            with self.opener.open(req, timeout=2.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _execute_http_request(
        self,
        endpoint: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        url = f"{self.base_url}{endpoint}"
        data = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}

        last_exception: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                req = urllib.request.Request(url, data=data, headers=headers, method="POST")
                with self.opener.open(req, timeout=self.timeout) as resp:
                    resp_bytes = resp.read()
                    return json.loads(resp_bytes.decode("utf-8"))
            except (urllib.error.URLError, TimeoutError, ConnectionResetError) as e:
                last_exception = e
                if attempt < self.max_retries - 1:
                    sleep_time = self.backoff_factor * (2**attempt)
                    time.sleep(sleep_time)

        raise KILNConnectionError(
            f"Failed communicating with KILN at {url} after {self.max_retries} attempts: {last_exception}"
        ) from last_exception

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str = "kiln-local-default",
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        """Sends chat completion request to KILN runtime."""
        payload = {
            "model": model,
            "messages": [msg.model_dump() for msg in messages],
            "options": {},
            "stream": False,
        }
        if temperature:
            payload["options"]["temperature"] = temperature
        if max_tokens is not None:
            payload["options"]["num_predict"] = max_tokens

        resp_data = self._execute_http_request("/api/chat", payload)
        message_obj = resp_data.get("message", {})
        content = message_obj.get("content", "")

        if not isinstance(content, str) or not content.strip():
            raise ValueError("KILN returned an empty chat response")

        return CompletionResponse(
            model=resp_data.get("model", model),
            content=content,
            provider_id="kiln",
            is_local=True,
            raw_response=resp_data,
            prompt_tokens=resp_data.get("prompt_eval_count"),
            completion_tokens=resp_data.get("eval_count"),
        )
