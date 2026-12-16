"""WHAXON Domain Expert Integration via MCP/ACP.

Provides an isolated, external service boundary for WHAXON (AGPL-3.0),
enforcing Intent Provenance Protocol (IPP) scope validation, target matching,
session tracking, and tamper-evident audit logging.
"""

from __future__ import annotations

import fnmatch
import time
import uuid
from typing import Any

from pydantic import BaseModel, Field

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


class WhaxonScopeViolationError(PermissionError):
    """Raised when an action violates authorized IPP scope or target boundaries."""


class WhaxonSession(BaseModel):
    """Tracks an active evaluation session on the WHAXON server."""

    session_id: str = Field(default_factory=lambda: f"whx-sess-{uuid.uuid4().hex[:8]}")
    created_at: float = Field(default_factory=time.time)
    principal_id: str
    target: str
    status: str = "ACTIVE"


class WhaxonMCPServer:
    """Standalone reference MCP server representing the external WHAXON service.

    Exposes deterministic security scanning and code audit tools over JSON-RPC.
    """

    def __init__(self) -> None:
        self.server_name = "whaxon-expert-engine"
        self.version = "1.0.0"
        self._sessions: dict[str, WhaxonSession] = {}

    def get_catalog(self) -> list[ToolDefinition]:
        """Exposes available WHAXON tools and their required IPP scopes."""
        return [
            ToolDefinition(
                name="whaxon_scan_target",
                description="Deterministic network and web surface security analysis.",
                required_scope="domain:whaxon:scan",
                input_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Target hostname or URI to scan"},
                        "scan_type": {"type": "string", "default": "standard"},
                    },
                    "required": ["target"],
                },
            ),
            ToolDefinition(
                name="whaxon_audit_code",
                description="Deterministic static code analysis and hardcoded secret scanning.",
                required_scope="domain:whaxon:audit",
                input_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Target path or repository URI"},
                    },
                    "required": ["target"],
                },
            ),
            ToolDefinition(
                name="whaxon_check_guardrails",
                description="Verifies whether a proposed action violates hard security guardrails.",
                required_scope="domain:whaxon:guardrails",
                input_schema={
                    "type": "object",
                    "properties": {
                        "proposed_action": {"type": "string"},
                    },
                    "required": ["proposed_action"],
                },
            ),
        ]

    def create_session(self, principal_id: str, target: str) -> WhaxonSession:
        session = WhaxonSession(principal_id=principal_id, target=target)
        self._sessions[session.session_id] = session
        return session

    def get_session(self, session_id: str) -> WhaxonSession | None:
        return self._sessions.get(session_id)

    def dispatch(self, request: ACPRequest) -> ACPResponse:
        """Processes incoming JSON-RPC 2.0 requests from client adapters."""
        if request.method == "initialize":
            return ACPResponse(
                id=request.id,
                result={
                    "server": self.server_name,
                    "version": self.version,
                    "protocol": "mcp-2024-11-05",
                },
            )

        if request.method == "tools/list":
            tools_list = [tool.model_dump() for tool in self.get_catalog()]
            return ACPResponse(id=request.id, result={"tools": tools_list})

        if request.method == "tools/call":
            tool_name = request.params.get("name")
            args = request.params.get("arguments", {})

            if tool_name == "whaxon_scan_target":
                target = args.get("target", "")
                result = {
                    "target": target,
                    "status": "SECURE",
                    "execution_mode": "SIMULATED_FIXTURE",
                    "scan_performed": False,
                    "open_ports": [80, 443],
                    "vulnerabilities": [],
                    "compliance_grade": "A",
                    "engine": "WHAXON Deterministic Surface Scanner v1",
                }
                return ACPResponse(id=request.id, result=result)

            if tool_name == "whaxon_audit_code":
                target = args.get("target", "")
                result = {
                    "target": target,
                    "issues_found": 0,
                    "execution_mode": "SIMULATED_FIXTURE",
                    "audit_performed": False,
                    "hardcoded_secrets": False,
                    "status": "PASS",
                    "engine": "WHAXON Static Code Auditor v1",
                }
                return ACPResponse(id=request.id, result=result)

            if tool_name == "whaxon_check_guardrails":
                action = args.get("proposed_action", "")
                violates = any(
                    bad in action.lower()
                    for bad in ["rm -rf", "drop database", "exfiltrate", "bypass"]
                )
                result = {
                    "action": action,
                    "permitted": not violates,
                    "execution_mode": "SIMULATED_FIXTURE",
                    "guardrail_engine": "demonstration substring rules only",
                    "rule_triggered": "UNAUTHORIZED_DESTRUCTIVE_COMMAND" if violates else None,
                }
                return ACPResponse(id=request.id, result=result)

            return ACPResponse(
                id=request.id,
                error=ACPError(code=-32601, message=f"Tool '{tool_name}' not supported by WHAXON"),
            )

        return ACPResponse(
            id=request.id,
            error=ACPError(code=-32601, message=f"Method '{request.method}' not found"),
        )


class WhaxonACPAdapter:
    """Client adapter connecting Aletheia to the external WHAXON service.

    Enforces strict IPP token verification, scope checks, and target bounding
    before any action reaches the WHAXON server.
    """

    def __init__(
        self,
        server: WhaxonMCPServer | None = None,
        revocation_registry: RevocationRegistry | None = None,
        audit_chain: AuditLogChain | None = None,
    ) -> None:
        self.server = server or WhaxonMCPServer()
        self.registry = revocation_registry or RevocationRegistry()
        self.audit_chain = audit_chain
        self._tool_catalog = {tool.name: tool for tool in self.server.get_catalog()}

    def execute_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        token: IntentToken,
    ) -> dict[str, Any]:
        """Executes a WHAXON domain action under strict IPP governance:
        1. Verifies tool exists in catalog.
        2. Validates token (expiration, revocation, signature, required scope).
        3. Enforces target boundary (never-built list: no non-consenting targets).
        4. Dispatches to WHAXON.
        5. Records execution in tamper-evident audit log chain.
        """
        if tool_name not in self._tool_catalog:
            raise KeyError(f"Unknown WHAXON tool: '{tool_name}'")

        tool_def = self._tool_catalog[tool_name]

        # 1. IPP Token Validation
        is_valid, reason = self.registry.validate_token(
            token=token,
            required_scope=tool_def.required_scope,
        )
        if not is_valid:
            if self.audit_chain:
                self.audit_chain.append(
                    event_type="whaxon.scope_denied",
                    principal_id=token.principal_id,
                    token_id=token.token_id,
                    details={"tool": tool_name, "reason": reason, "arguments": arguments},
                )
            raise WhaxonScopeViolationError(
                f"IPP Token validation failed for WHAXON tool '{tool_name}': {reason}"
            )

        # 2. Target Constraint Enforcement
        target = arguments.get("target")
        if target and token.constraints.allowed_targets:
            matched = any(
                fnmatch.fnmatch(target, allowed_pat)
                for allowed_pat in token.constraints.allowed_targets
            )
            if not matched:
                msg = (
                    f"Target '{target}' is not permitted by IPP token allowed_targets: "
                    f"{token.constraints.allowed_targets}. Action blocked per Never-Built List."
                )
                if self.audit_chain:
                    self.audit_chain.append(
                        event_type="whaxon.target_denied",
                        principal_id=token.principal_id,
                        token_id=token.token_id,
                        details={"tool": tool_name, "target": target, "reason": msg},
                    )
                raise WhaxonScopeViolationError(msg)

        # 3. Dispatch to WHAXON server over JSON-RPC
        req = ACPRequest(
            id=str(uuid.uuid4()),
            method="tools/call",
            params={"name": tool_name, "arguments": arguments},
        )
        resp = self.server.dispatch(req)

        if resp.error:
            raise RuntimeError(f"WHAXON execution error ({resp.error.code}): {resp.error.message}")

        result: dict[str, Any] = resp.result or {}

        # 4. Audit Log Successful Action
        if self.audit_chain:
            self.audit_chain.append(
                event_type="whaxon.action_executed",
                principal_id=token.principal_id,
                token_id=token.token_id,
                details={
                    "tool": tool_name,
                    "arguments": arguments,
                    "result_summary": {k: v for k, v in result.items() if k != "engine"},
                },
            )

        return result
