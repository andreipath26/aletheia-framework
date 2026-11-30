"""Unit tests for Agent Client Protocol (ACP) and IPP governance enforcement."""

from aletheia.acp import ACPRequest, MockACPModule
from aletheia.ipp import KeyPair, RevocationRegistry, create_root_token
from aletheia.log import AuditLogChain


def test_acp_handshake_and_tool_listing():
    """Verify ACP initialization and tools/list request dispatch."""
    module = MockACPModule()

    # Handshake
    init_req = ACPRequest(id=1, method="initialize")
    init_res = module.handle_request(init_req)
    assert init_res.error is None
    assert init_res.result["module_id"] == "mock-expert-v1"

    # List tools
    list_req = ACPRequest(id=2, method="tools/list")
    list_res = module.handle_request(list_req)
    assert list_res.error is None
    tools = list_res.result["tools"]
    tool_names = [t["name"] for t in tools]
    assert "echo" in tool_names
    assert "diagnose_security" in tool_names


def test_acp_tool_call_without_token_rejected():
    """Verify that calling an ACP tool without an IPP token is blocked."""
    module = MockACPModule()
    call_req = ACPRequest(
        id=3,
        method="tools/call",
        params={"name": "echo", "arguments": {"message": "hello"}},
    )
    res = module.handle_request(call_req)
    assert res.error is not None
    assert "missing required 'ipp_token'" in res.error.message


def test_acp_tool_call_with_missing_scope_rejected():
    """Verify that calling an ACP tool with a token lacking the required scope is blocked."""
    module = MockACPModule()
    principal = KeyPair.generate()
    agent = KeyPair.generate()

    # Token grants documents:read, but echo requires mock:echo
    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["documents:read"],
    )

    call_req = ACPRequest(
        id=4,
        method="tools/call",
        params={
            "name": "echo",
            "arguments": {"message": "hello"},
            "ipp_token": token.model_dump(),
        },
    )
    res = module.handle_request(call_req)
    assert res.error is not None
    assert "does not grant required scope 'mock:echo'" in res.error.message


def test_acp_tool_call_success_and_audit(tmp_path):
    """Verify successful tool invocation with valid IPP token and tamper-evident audit logging."""
    log_file = tmp_path / "audit.jsonl"
    audit_chain = AuditLogChain(log_file_path=log_file)
    registry = RevocationRegistry()

    module = MockACPModule(revocation_registry=registry, audit_chain=audit_chain)

    principal = KeyPair.generate()
    agent = KeyPair.generate()

    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["mock:echo", "security:audit"],
    )

    call_req = ACPRequest(
        id=5,
        method="tools/call",
        params={
            "name": "diagnose_security",
            "arguments": {"target_url": "https://example.local"},
            "ipp_token": token.model_dump(),
        },
    )
    res = module.handle_request(call_req)
    assert res.error is None
    assert res.result["content"]["status"] == "PASS"

    # Verify audit log recorded execution
    is_valid, err = audit_chain.verify_integrity()
    assert is_valid is True
    assert err is None
