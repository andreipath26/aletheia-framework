"""Base model provider interface for Aletheia Framework."""

from __future__ import annotations

import abc
from typing import Any, AsyncIterator, Iterator
from pydantic import BaseModel, Field


class CompletionMessage(BaseModel):
    """Chat message structure."""

    role: str = Field(description="Role of the author ('system', 'user', 'assistant')")
    content: str = Field(description="Textual content")


class CompletionResponse(BaseModel):
    """Standardized response from an inference provider."""

    model: str
    content: str
    raw_response: dict[str, Any] = Field(default_factory=dict)
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class BaseProvider(abc.ABC):
    """Abstract base class for all LLM and inference runtime providers."""

    def __init__(self, provider_id: str, base_url: str) -> None:
        self.provider_id = provider_id
        self.base_url = base_url.rstrip("/")

    @abc.abstractmethod
    def is_available(self) -> bool:
        """Checks if the provider backend is reachable and responsive."""
        pass

    @abc.abstractmethod
    def generate(
        self,
        messages: list[CompletionMessage],
        model: str,
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> CompletionResponse:
        """Generates a synchronous completion response."""
        pass
