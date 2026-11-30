"""Unit tests for Intent Provenance Protocol (IPP) SDK."""

import time
import pytest
from aletheia.ipp import (
    Constraints,
    KeyPair,
    NarrowingViolationError,
    RevocationRegistry,
    canonical_json_bytes,
    create_root_token,
    delegate_token,
    verify_signature,
)


def test_keypair_generation_and_signing():
    """Verify keypair generation, base64 ID format, signing, and verification."""
    kp = KeyPair.generate()
    assert kp.public_key_id.startswith("ed25519:")

    data = {"action": "scan", "target": "local://docs/test.txt"}
    signature = kp.sign(data)
    assert isinstance(signature, str)
    assert len(signature) > 0

    # Verification success
    assert verify_signature(kp.public_key_id, data, signature) is True

    # Verification failure on tampered data
    tampered_data = {"action": "scan", "target": "local://docs/other.txt"}
    assert verify_signature(kp.public_key_id, tampered_data, signature) is False

    # Verification failure with wrong public key
    other_kp = KeyPair.generate()
    assert verify_signature(other_kp.public_key_id, data, signature) is False


def test_canonical_json_determinism():
    """Verify that dictionary key order does not change serialized byte representation."""
    d1 = {"b": 2, "a": 1, "nested": {"y": 20, "x": 10}}
    d2 = {"nested": {"x": 10, "y": 20}, "a": 1, "b": 2}
    assert canonical_json_bytes(d1) == canonical_json_bytes(d2)


def test_root_token_creation_and_validation():
    """Verify root token creation, signature verification, and basic properties."""
    principal = KeyPair.generate()
    agent = KeyPair.generate()

    token = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent.public_key_id,
        scopes=["documents:read", "query:advise"],
        ttl_seconds=3600,
        delegation_depth=2,
        constraints=Constraints(max_sensitivity="S2", spend_limit_cents=0),
    )

    assert token.parent_token_id is None
    assert token.principal_id == principal.public_key_id
    assert token.delegate_id == agent.public_key_id
    assert token.delegation_depth == 2
    assert token.verify_signature() is True
    assert token.is_expired() is False


def test_token_delegation_narrowing_success():
    """Verify that a compliant child token is successfully created and verified."""
    principal = KeyPair.generate()
    agent_1 = KeyPair.generate()
    agent_2 = KeyPair.generate()

    parent = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent_1.public_key_id,
        scopes=["documents:read", "documents:write", "query:advise"],
        ttl_seconds=3600,
        delegation_depth=2,
        constraints=Constraints(max_sensitivity="S2", spend_limit_cents=100),
    )

    # Agent 1 delegates to Agent 2 with narrowed parameters
    child = delegate_token(
        parent=parent,
        delegator_keypair=agent_1,
        delegate_pubkey_id=agent_2.public_key_id,
        scopes=["documents:read"],  # narrowed subset
        ttl_seconds=1800,           # narrowed duration
        delegation_depth=1,         # decremented depth
        constraints=Constraints(max_sensitivity="S1", spend_limit_cents=50),
    )

    assert child.parent_token_id == parent.token_id
    assert child.principal_id == principal.public_key_id
    assert child.delegate_id == agent_2.public_key_id
    assert child.scopes == ["documents:read"]
    assert child.delegation_depth == 1
    assert len(child.lineage) == 1
    assert child.lineage[0].token_id == parent.token_id
    assert child.verify_signature() is True


def test_narrowing_invariant_violations():
    """Test various violations of the Narrowing Invariant and verify they are rejected."""
    principal = KeyPair.generate()
    agent_1 = KeyPair.generate()
    agent_2 = KeyPair.generate()

    parent = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent_1.public_key_id,
        scopes=["documents:read"],
        ttl_seconds=1000,
        delegation_depth=1,
        constraints=Constraints(
            max_sensitivity="S2",
            spend_limit_cents=50,
            allowed_targets=["local://docs/*"],
        ),
    )

    # 1. Scope expansion violation
    with pytest.raises(NarrowingViolationError, match="Child scope 'system:admin' is not granted"):
        delegate_token(
            parent=parent,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
            scopes=["documents:read", "system:admin"],
        )

    # 2. Expiry extension violation
    with pytest.raises(NarrowingViolationError, match="exceeds parent expires_at"):
        delegate_token(
            parent=parent,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
            ttl_seconds=5000,  # exceeds parent's 1000s
        )

    # 3. Delegation depth escalation violation
    with pytest.raises(NarrowingViolationError, match="exceeds allowed limit"):
        delegate_token(
            parent=parent,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
            delegation_depth=2,  # parent depth is 1, so max child depth is 0
        )

    # 4. Sensitivity escalation violation (S2 -> S3)
    with pytest.raises(NarrowingViolationError, match="Child max_sensitivity 'S3' exceeds parent limit 'S2'"):
        delegate_token(
            parent=parent,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
            constraints=Constraints(max_sensitivity="S3"),
        )

    # 5. Spend limit escalation violation
    with pytest.raises(NarrowingViolationError, match="Child spend_limit_cents.*exceeds parent limit"):
        delegate_token(
            parent=parent,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
            constraints=Constraints(spend_limit_cents=100),
        )

    # 6. Target pattern violation
    with pytest.raises(NarrowingViolationError, match="is not covered by parent allowed_targets"):
        delegate_token(
            parent=parent,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
            constraints=Constraints(allowed_targets=["remote://external/*"]),
        )


def test_delegation_depth_exhaustion():
    """Verify that a token with delegation_depth 0 cannot delegate further."""
    principal = KeyPair.generate()
    agent_1 = KeyPair.generate()
    agent_2 = KeyPair.generate()

    token_depth_0 = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent_1.public_key_id,
        scopes=["documents:read"],
        delegation_depth=0,
    )

    with pytest.raises(NarrowingViolationError, match="delegation_depth 0; further delegation is prohibited"):
        delegate_token(
            parent=token_depth_0,
            delegator_keypair=agent_1,
            delegate_pubkey_id=agent_2.public_key_id,
        )


def test_revocation_registry_and_lineage_cascade(tmp_path):
    """Verify local revocation and recursive lineage invalidation."""
    db_file = tmp_path / "revocations.db"
    registry = RevocationRegistry(db_path=db_file)

    principal = KeyPair.generate()
    agent_1 = KeyPair.generate()
    agent_2 = KeyPair.generate()

    parent = create_root_token(
        principal_keypair=principal,
        delegate_pubkey_id=agent_1.public_key_id,
        scopes=["documents:read"],
        delegation_depth=2,
    )

    child = delegate_token(
        parent=parent,
        delegator_keypair=agent_1,
        delegate_pubkey_id=agent_2.public_key_id,
        delegation_depth=0,
    )

    # Both valid initially
    assert registry.validate_token(parent)[0] is True
    assert registry.validate_token(child, required_scope="documents:read")[0] is True

    # Revoking parent must invalidate child
    registry.revoke(parent.token_id, reason="Security rotation")
    assert registry.is_revoked(parent.token_id) is True

    valid_parent, reason_parent = registry.validate_token(parent)
    assert valid_parent is False
    assert "revoked" in reason_parent

    valid_child, reason_child = registry.validate_token(child)
    assert valid_child is False
    assert "Ancestor token" in reason_child
