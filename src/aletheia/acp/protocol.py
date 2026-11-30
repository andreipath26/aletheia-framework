"""Agent Client Protocol (ACP) Message and Schema Definitions.

Implements JSON-RPC 2.0 based protocol for inter-module agent communication and governance.
"""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field

ACP_PROTOCOL_VERSION = "2026-03-01"


class ToolDefinition(BaseModel):
    """Specification of a capability/tool exposed by an ACP module."""

    name: str = Field(description="Unique tool identifier name")
    description: str = Field(description="Human-readable description of tool behavior")
    input_schema: dict[str, Any] = Field(default_factory=dict, description="JSON Schema for inputs")
    required_scope: str = Field(description="Required IPP token scope to invoke this tool")


class ACPRequest(BaseModel):
    """JSON-RPC 2.0 compliant request for ACP."""

    jsonrpc: str = Field(default="2.0")
    id: str | int = Field(description="Correlation request identifier")
    method: str = Field(description="Invoked method (e.g., 'initialize', 'tools/list', 'tools/call')")
    params: dict[str, Any] = Field(default_factory=dict, description="Parameters dictionary")


class ACPError(BaseModel):
    """JSON-RPC 2.0 compliant error object."""

    code: int = Field(description="Error code")
    message: str = Field(description="Human-readable error explanation")
    data: Any | None = Field(default=None, description="Optional extra error details")


class ACPResponse(BaseModel):
    """JSON-RPC 2.0 compliant response for ACP."""

    jsonrpc: str = Field(default="2.0")
    id: str | int = Field(description="Correlation request identifier")
    result: Any | None = Field(default=None, description="Successful payload")
    error: ACPError | None = Field(default=None, description="Error payload if failed")
