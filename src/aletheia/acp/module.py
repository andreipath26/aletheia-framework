"""ACP Module interface, validator, and mock implementation."""

from __future__ import annotations

import abc
from typing import Any, Callable

from aletheia.acp.protocol import (
    ACP_PROTOCOL_VERSION,
    ACPError,
    ACPRequest,
    ACPResponse,
    ToolDefinition,
)
from aletheia.ipp.registry import RevocationRegistry
from aletheia.ipp.token import IntentToken
from aletheia.log.chain import AuditLogChain


class ACPModule(abc.ABC):
    """Abstract Base Class for an Agent Client Protocol (ACP) module."""

    def __init__(
        self,
        module_id: str,
        name: str,
        revocation_registry: RevocationRegistry | None = None,
        audit_chain: AuditLogChain | None = None,
    ) -> None:
        self.module_id = module_id
        self.name = name
        self.registry = revocation_registry or RevocationRegistry()
        self.audit_chain = audit_chain
        self._tools: dict[str, tuple[ToolDefinition, Callable[..., Any]]] = {}

    def register_tool(
        self,
        name: str,
        description: str,
        required_scope: str,
        handler: Callable[..., Any],
        input_schema: dict[str, Any] | None = None,
    ) -> None:
        """Registers a callable tool on this module with an explicit required IPP scope."""
        tool_def = ToolDefinition(
            name=name,
            description=description,
            required_scope=required_scope,
            input_schema=input_schema or {},
        )
        self._tools[name] = (tool_def, handler)

    def list_tools(self) -> list[ToolDefinition]:
        """Returns the definitions of all tools registered on this module."""
        return [tool_def for tool_def, _ in self._tools.values()]

    def handle_request(self, request: ACPRequest) -> ACPResponse:
        """Dispatches an incoming JSON-RPC ACP request."""
        if request.method == "initialize":
            return ACPResponse(
                id=request.id,
                result={
                    "protocol_version": ACP_PROTOCOL_VERSION,
                    "module_id": self.module_id,
                    "module_name": self.name,
                },
            )

        if request.method == "tools/list":
            tools_list = [tool.model_dump() for tool in self.list_tools()]
            return ACPResponse(id=request.id, result={"tools": tools_list})

        if request.method == "tools/call":
            return self._handle_tool_call(request)

        return ACPResponse(
            id=request.id,
            error=ACPError(code=-32601, message=f"Method '{request.method}' not found"),
        )

    def _handle_tool_call(self, request: ACPRequest) -> ACPResponse:
        tool_name = request.params.get("name")
        arguments = request.params.get("arguments", {})
        raw_token = request.params.get("ipp_token")

        if not tool_name or tool_name not in self._tools:
            return ACPResponse(
                id=request.id,
                error=ACPError(code=-32602, message=f"Unknown tool '{tool_name}'"),
            )

        tool_def, handler = self._tools[tool_name]

        # Enforce Intent Provenance Protocol (IPP) Token Governance
        if not raw_token:
            return ACPResponse(
                id=request.id,
                error=ACPError(
                    code=-32001,
                    message="Governance violation: invocation missing required 'ipp_token'.",
                ),
            )

        try:
            if isinstance(raw_token, dict):
                token = IntentToken(**raw_token)
            elif isinstance(raw_token, IntentToken):
                token = raw_token
            else:
                return ACPResponse(
                    id=request.id,
                    error=ACPError(code=-32002, message="Invalid token format"),
                )
        except Exception as e:
            return ACPResponse(
                id=request.id,
                error=ACPError(code=-32002, message=f"Failed parsing IPP token: {e}"),
            )

        # Validate token against registry and check required scope
        is_valid, reason = self.registry.validate_token(token, required_scope=tool_def.required_scope)
        if not is_valid:
            # Audit log rejected attempt
            if self.audit_chain:
                self.audit_chain.append(
                    event_type="policy.denied",
                    principal_id=token.principal_id,
                    token_id=token.token_id,
                    details={"tool": tool_name, "reason": reason},
                )
            return ACPResponse(
                id=request.id,
                error=ACPError(code=-32003, message=f"IPP validation failed: {reason}"),
            )

        # Execute handler
        try:
            result = handler(**arguments)
            # Audit log successful execution
            if self.audit_chain:
                self.audit_chain.append(
                    event_type="action.executed",
                    principal_id=token.principal_id,
                    token_id=token.token_id,
                    details={"tool": tool_name, "arguments": arguments},
                )
            return ACPResponse(id=request.id, result={"content": result})
        except Exception as e:
            return ACPResponse(
                id=request.id,
                error=ACPError(code=-32000, message=f"Tool execution failed: {e}"),
            )


class MockACPModule(ACPModule):
    """Mock ACP module exposing deterministic testing tools."""

    def __init__(
        self,
        module_id: str = "mock-expert-v1",
        name: str = "Mock Domain Expert",
        revocation_registry: RevocationRegistry | None = None,
        audit_chain: AuditLogChain | None = None,
    ) -> None:
        super().__init__(
            module_id=module_id,
            name=name,
            revocation_registry=revocation_registry,
            audit_chain=audit_chain,
        )
        self.register_tool(
            name="echo",
            description="Returns the provided message directly",
            required_scope="mock:echo",
            handler=self._echo_handler,
        )
        self.register_tool(
            name="diagnose_security",
            description="Performs mock deterministic security analysis on a target",
            required_scope="security:audit",
            handler=self._security_handler,
        )

    def _echo_handler(self, message: str) -> str:
        return f"Echo: {message}"

    def _security_handler(self, target_url: str) -> dict[str, Any]:
        return {
            "target": target_url,
            "status": "PASS",
            "findings": [],
            "provenance": "Mock Deterministic Engine",
        }
