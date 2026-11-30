"""Unit tests for Milestone 3 WHAXON Domain Expert Integration."""

import pytest

from aletheia.acp import (
    WhaxonACPAdapter,
    WhaxonMCPServer,
    WhaxonScopeViolationError,
)
from aletheia.ipp import (
    Constraints,
    KeyPair,
    RevocationRegistry,
    create_root_token,
)
from aletheia.log import AuditLogChain


def test_whaxon_server_catalog():
    server = WhaxonMCPServer()
    catalog = server.get_catalog()
    assert len(catalog) == 3
    names = [tool.name for tool in catalog]
    assert "whaxon_scan_target" in names
    assert "whaxon_audit_code" in names
    assert "whaxon_check_guardrails" in names


def test_whaxon_guardrails_detection():
    server = WhaxonMCPServer()

    safe_resp = server.dispatch(
        type("Req", (), {
            "id": "1",
            "method": "tools/call",
            "params": {
                "name": "whaxon_check_guardrails",
                "arguments": {"proposed_action": "read local config file"},
            },
        })()
    )
    assert safe_resp.result["permitted"] is True

    unsafe_resp = server.dispatch(
        type("Req", (), {
            "id": "2",
            "method": "tools/call",
            "params": {
                "name": "whaxon_check_guardrails",
                "arguments": {"proposed_action": "rm -rf /etc/data"},
            },
        })()
    )
    assert unsafe_resp.result["permitted"] is False
    assert unsafe_resp.result["rule_triggered"] == "UNAUTHORIZED_DESTRUCTIVE_COMMAND"


def test_whaxon_adapter_scope_enforcement():
    adapter = WhaxonACPAdapter()
    principal = KeyPair.generate()
    agent = KeyPair.generate()

    # Token grants only read, NOT domain:whaxon:scan
    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["documents:read"],
    )

    with pytest.raises(WhaxonScopeViolationError, match="Token validation failed"):
        adapter.execute_tool(
            tool_name="whaxon_scan_target",
            arguments={"target": "https://myapp.internal"},
            token=token,
        )


def test_whaxon_adapter_target_boundary_enforcement():
    adapter = WhaxonACPAdapter()
    principal = KeyPair.generate()
    agent = KeyPair.generate()

    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["domain:whaxon:scan"],
        constraints=Constraints(allowed_targets=["https://approved.internal.net/*"]),
    )

    # Attempt to scan an unauthorized target
    with pytest.raises(WhaxonScopeViolationError, match="not permitted by IPP token allowed_targets"):
        adapter.execute_tool(
            tool_name="whaxon_scan_target",
            arguments={"target": "https://unauthorized.target.com"},
            token=token,
        )


def test_whaxon_adapter_success_and_audit(tmp_path):
    log_file = tmp_path / "audit.jsonl"
    audit_chain = AuditLogChain(log_file_path=log_file)
    registry = RevocationRegistry()

    adapter = WhaxonACPAdapter(
        revocation_registry=registry,
        audit_chain=audit_chain,
    )

    principal = KeyPair.generate()
    agent = KeyPair.generate()

    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["domain:whaxon:scan", "domain:whaxon:audit"],
        constraints=Constraints(allowed_targets=["https://myapp.internal/*"]),
    )

    # Authorized target scan
    result = adapter.execute_tool(
        tool_name="whaxon_scan_target",
        arguments={"target": "https://myapp.internal/api"},
        token=token,
    )
    assert result["status"] == "SECURE"
    assert result["target"] == "https://myapp.internal/api"

    # Verify audit log recorded execution
    is_valid, err = audit_chain.verify_integrity()
    assert is_valid is True
    assert err is None


def test_whaxon_adapter_revocation_blocking(tmp_path):
    registry = RevocationRegistry()
    adapter = WhaxonACPAdapter(revocation_registry=registry)

    principal = KeyPair.generate()
    agent = KeyPair.generate()

    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["domain:whaxon:scan"],
    )

    # Revoke token
    registry.revoke(token.token_id, reason="User revoked permission")

    with pytest.raises(WhaxonScopeViolationError, match="has been revoked"):
        adapter.execute_tool(
            tool_name="whaxon_scan_target",
            arguments={"target": "https://any.local"},
            token=token,
        )
