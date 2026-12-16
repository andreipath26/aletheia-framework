"""Provider Registry with mid-session switching and IPP governance enforcement."""

from __future__ import annotations

from typing import Any

from aletheia.ipp.registry import RevocationRegistry
from aletheia.ipp.token import IntentToken
from aletheia.providers.base import BaseProvider


class ProviderGovernanceError(PermissionError):
    """Raised when IPP token constraints prohibit using a specific inference provider."""


class ProviderRegistry:
    """Manages active providers and enforces IPP governance constraints."""

    def __init__(self, revocation_registry: RevocationRegistry | None = None) -> None:
        self._providers: dict[str, BaseProvider] = {}
        self._active_provider_id: str | None = None
        self.revocation_registry = revocation_registry or RevocationRegistry()

    def register(self, provider: BaseProvider, set_active: bool = False) -> None:
        """Registers a provider into the catalog."""
        self._providers[provider.provider_id] = provider
        if set_active or self._active_provider_id is None:
            self._active_provider_id = provider.provider_id

    def get(self, provider_id: str) -> BaseProvider:
        """Retrieves a provider by ID."""
        if provider_id not in self._providers:
            raise KeyError(f"Provider '{provider_id}' is not registered.")
        return self._providers[provider_id]

    def set_active(self, provider_id: str) -> None:
        """Switches the active provider mid-session."""
        if provider_id not in self._providers:
            raise KeyError(f"Cannot activate unknown provider '{provider_id}'.")
        self._active_provider_id = provider_id

    def get_active(self) -> BaseProvider:
        """Returns the currently active provider."""
        if self._active_provider_id is None or self._active_provider_id not in self._providers:
            raise RuntimeError("No active provider is registered.")
        return self._providers[self._active_provider_id]

    def list_providers(self) -> list[dict[str, Any]]:
        """Lists metadata for all registered providers."""
        return [
            {
                "provider_id": p.provider_id,
                "is_local": p.is_local,
                "base_url": p.base_url,
                "supported_models": p.supported_models,
                "is_active": p.provider_id == self._active_provider_id,
                "is_available": p.is_available(),
            }
            for p in self._providers.values()
        ]

    def resolve_for_token(
        self,
        provider_id: str | None = None,
        token: IntentToken | None = None,
    ) -> BaseProvider:
        """Resolves a provider while strictly enforcing IPP token governance constraints.

        Constraints enforced:
        1. S3 Sensitivity: Sovereign data must never leave local hardware.
        2. Spend Limit: If spend_limit_cents is 0, commercial cloud providers are prohibited.
        """
        pid = provider_id or self._active_provider_id
        if not pid:
            raise RuntimeError("No provider specified and no active provider configured.")

        provider = self.get(pid)

        if token is None:
            if not provider.is_local:
                raise ProviderGovernanceError("Cloud inference requires an explicit validated IPP token.")
            return provider

        valid, reason = self.revocation_registry.validate_token(token)
        if not valid:
            raise ProviderGovernanceError(f"IPP token validation failed: {reason}")

        if not provider.is_local:
            if token.constraints.max_sensitivity == "S3":
                raise ProviderGovernanceError(
                    f"IPP Governance violation: Token sensitivity is 'S3' (sovereign). "
                    f"Cloud provider '{provider.provider_id}' is prohibited; only local execution is permitted."
                )
            if token.constraints.spend_limit_cents <= 0:
                raise ProviderGovernanceError(
                    "IPP Governance violation: Token spend limit is 0 cents. Cloud inference is prohibited."
                )
            if not token.constraints.allow_cloud:
                raise ProviderGovernanceError("Cloud inference requires explicit per-query IPP consent.")
            if token.constraints.max_sensitivity != "S1":
                raise ProviderGovernanceError("Cloud inference is limited to S1 data until redaction is implemented.")

        return provider
