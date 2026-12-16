"""Fallback provider chain for automatic failover across local and cloud backends."""

from __future__ import annotations

import logging
from typing import Any

from aletheia.providers.base import BaseProvider, CompletionMessage, CompletionResponse
from aletheia.ipp.token import IntentToken

logger = logging.getLogger(__name__)


class FallbackProvider(BaseProvider):
    """Orchestrates an ordered failover sequence across multiple inference providers."""

    def __init__(
        self,
        providers: list[BaseProvider],
        provider_id: str = "fallback-chain",
    ) -> None:
        if not providers:
            raise ValueError("FallbackProvider requires at least one provider in the chain.")

        super().__init__(
            provider_id=provider_id,
            base_url=providers[0].base_url,
            is_local=all(p.is_local for p in providers),
            supported_models=[m for p in providers for m in p.supported_models],
        )
        self.providers = providers

    def is_available(self) -> bool:
        """Returns True if at least one provider in the chain is currently available."""
        return any(p.is_available() for p in self.providers)

    def generate(
        self,
        messages: list[CompletionMessage],
        model: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        """Attempts generation through providers sequentially until one succeeds."""
        failures: list[dict[str, Any]] = []

        for provider in self.providers:
            try:
                # Use provider default model if requested model isn't in supported_models
                target_model = model
                if model not in provider.supported_models and provider.supported_models:
                    target_model = provider.supported_models[0]

                resp = provider.generate(
                    messages=messages,
                    model=target_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                if failures:
                    resp.raw_response["fallback_history"] = failures
                return resp
            except Exception as e:
                logger.warning(
                    "Provider '%s' failed in fallback chain: %s", provider.provider_id, e
                )
                failures.append({
                    "provider_id": provider.provider_id,
                    "error": str(e),
                })

        raise ConnectionError(
            f"All {len(self.providers)} providers in the fallback chain failed: {failures}"
        )

    def generate_authorized(
        self,
        messages: list[CompletionMessage],
        model: str,
        token: IntentToken,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        """Fail over only among providers permitted by this query's signed grant."""
        eligible = [
            provider for provider in self.providers
            if provider.is_local or (
                token.constraints.max_sensitivity == "S1"
                and token.constraints.allow_cloud
                and token.constraints.spend_limit_cents > 0
            )
        ]
        if not eligible:
            raise PermissionError("IPP constraints prohibit every provider in the fallback chain.")
        failures: list[dict[str, Any]] = []
        for provider in eligible:
            try:
                target_model = model
                if model not in provider.supported_models and provider.supported_models:
                    target_model = provider.supported_models[0]
                response = provider.generate(messages, target_model, temperature, max_tokens)
                if failures:
                    response.raw_response["fallback_history"] = failures
                return response
            except Exception as exc:
                failures.append({"provider_id": provider.provider_id, "error": str(exc)})
                logger.warning("Authorized provider '%s' failed: %s", provider.provider_id, exc)
        raise ConnectionError(f"All IPP-eligible providers failed: {failures}")
