"""Implementation of the Narrowing Invariant and delegation logic for IPP.

Guarantee: A Derived Token MUST be strictly less than or equal to its Parent Token
in every dimension of scope, delegation depth, duration, and constraints.
"""

from __future__ import annotations

import fnmatch
import time
from typing import Any

from aletheia.ipp.crypto import KeyPair, verify_signature
from aletheia.ipp.token import Constraints, IntentToken, LineageEntry

SENSITIVITY_RANK: dict[str, int] = {
    "S1": 1,  # Public / lowest sensitivity
    "S2": 2,  # Internal / redacted
    "S3": 3,  # Sovereign / local-only / highest sensitivity
}


class NarrowingViolationError(ValueError):
    """Raised when a derived token violates the Narrowing Invariant."""


def verify_narrowing_invariant(
    parent: IntentToken,
    child_scopes: list[str],
    child_expires_at: float,
    child_delegation_depth: int,
    child_constraints: Constraints,
) -> tuple[bool, str | None]:
    """Validates that proposed child token parameters strictly satisfy the Narrowing Invariant.

    Returns:
        (True, None) if compliant.
        (False, error_reason) if a violation is detected.
    """
    # 1. Delegation depth exhaustion
    if parent.delegation_depth <= 0:
        return False, f"Parent token {parent.token_id} has delegation_depth 0; further delegation is prohibited."

    # 2. Delegation depth must strictly decrement
    if child_delegation_depth > (parent.delegation_depth - 1):
        return (
            False,
            f"Child delegation_depth ({child_delegation_depth}) exceeds allowed limit ({parent.delegation_depth - 1}).",
        )

    # 3. Lifetime narrowing
    if child_expires_at > parent.expires_at:
        return (
            False,
            f"Child expires_at ({child_expires_at}) exceeds parent expires_at ({parent.expires_at}).",
        )

    # 4. Scope narrowing: child.scopes must be a subset of parent.scopes
    parent_scopes = set(parent.scopes)
    for scope in child_scopes:
        if scope not in parent_scopes:
            return False, f"Child scope '{scope}' is not granted by parent token scopes {sorted(parent_scopes)}."

    # 5. Sensitivity narrowing
    parent_sens = SENSITIVITY_RANK.get(parent.constraints.max_sensitivity, 2)
    child_sens = SENSITIVITY_RANK.get(child_constraints.max_sensitivity, 2)
    if child_sens > parent_sens:
        return (
            False,
            f"Child max_sensitivity '{child_constraints.max_sensitivity}' exceeds parent limit '{parent.constraints.max_sensitivity}'.",
        )

    # 6. Spend limit narrowing
    if child_constraints.spend_limit_cents > parent.constraints.spend_limit_cents:
        return (
            False,
            f"Child spend_limit_cents ({child_constraints.spend_limit_cents}) exceeds parent limit ({parent.constraints.spend_limit_cents}).",
        )
    if child_constraints.allow_cloud and not parent.constraints.allow_cloud:
        return False, "Child cannot grant cloud consent that the parent token does not grant."
    if child_constraints.custom_rules != parent.constraints.custom_rules:
        return False, "Custom constraints must remain identical until their narrowing semantics are defined."

    # 7. Allowed targets narrowing: all child target patterns must be covered by parent targets
    if parent.constraints.allowed_targets:
        if not child_constraints.allowed_targets:
            # If parent restricts targets, child cannot have empty (unrestricted) targets
            return False, "Parent restricts allowed_targets; child cannot have unrestricted targets."
        for child_target in child_constraints.allowed_targets:
            child_has_wildcards = any(char in child_target for char in "*?[")
            matched = any(
                child_target == parent_target
                or (not child_has_wildcards and fnmatch.fnmatch(child_target, parent_target))
                for parent_target in parent.constraints.allowed_targets
            )
            if not matched:
                return (
                    False,
                    f"Child target pattern '{child_target}' is not covered by parent allowed_targets {parent.constraints.allowed_targets}.",
                )

    return True, None


def _has_authentic_lineage(token: IntentToken) -> bool:
    if token.parent_token_id is None:
        return not token.lineage and token.verify_signature(token.principal_id)
    if not token.lineage:
        return False
    previous: IntentToken | None = None
    for entry in token.lineage:
        payload = entry.signed_payload
        if not payload or payload.get("token_id") != entry.token_id:
            return False
        if payload.get("principal_id") != token.principal_id:
            return False
        if payload.get("delegate_id") != entry.delegate_id:
            return False
        issuer = token.principal_id if previous is None else previous.delegate_id
        if entry.issuer_id != issuer or not verify_signature(issuer, payload, entry.signature):
            return False
        try:
            ancestor = IntentToken(**{**payload, "signature": entry.signature})
        except Exception:
            return False
        if ancestor.parent_token_id != (previous.token_id if previous else None):
            return False
        if previous is not None:
            narrowed, _ = verify_narrowing_invariant(
                previous, ancestor.scopes, ancestor.expires_at,
                ancestor.delegation_depth, ancestor.constraints,
            )
            if not narrowed:
                return False
        previous = ancestor
    if previous is None or token.parent_token_id != previous.token_id:
        return False
    narrowed, _ = verify_narrowing_invariant(
        previous, token.scopes, token.expires_at, token.delegation_depth, token.constraints
    )
    return narrowed and token.verify_signature(previous.delegate_id)


def delegate_token(
    parent: IntentToken,
    delegator_keypair: KeyPair,
    delegate_pubkey_id: str,
    scopes: list[str] | None = None,
    ttl_seconds: float | None = None,
    delegation_depth: int | None = None,
    constraints: Constraints | None = None,
) -> IntentToken:
    """Derives a new IntentToken from a parent token, enforcing the Narrowing Invariant.

    The delegator_keypair must correspond to the parent token's delegate_id.
    """
    if delegator_keypair.public_key_id != parent.delegate_id:
        raise NarrowingViolationError(
            f"Signer {delegator_keypair.public_key_id} is not the authorized delegate {parent.delegate_id} of parent token."
        )

    # Verify parent signature before allowing delegation
    if not _has_authentic_lineage(parent):
        raise NarrowingViolationError("Parent token signature or delegation lineage verification failed.")

    now = time.time()
    if parent.is_expired(now):
        raise NarrowingViolationError(f"Parent token {parent.token_id} has expired.")

    # Defaults to narrowing
    child_scopes = list(scopes) if scopes is not None else list(parent.scopes)
    if ttl_seconds is not None:
        child_expires_at = now + ttl_seconds
    else:
        child_expires_at = parent.expires_at

    child_depth = (
        delegation_depth if delegation_depth is not None else max(0, parent.delegation_depth - 1)
    )
    child_constraints = constraints or parent.constraints.model_copy()

    # Validate invariant
    is_valid, reason = verify_narrowing_invariant(
        parent=parent,
        child_scopes=child_scopes,
        child_expires_at=child_expires_at,
        child_delegation_depth=child_depth,
        child_constraints=child_constraints,
    )
    if not is_valid:
        raise NarrowingViolationError(f"Narrowing Invariant violation: {reason}")

    # Build lineage chain
    lineage = list(parent.lineage)
    lineage.append(
        LineageEntry(
            token_id=parent.token_id,
            issuer_id=parent.principal_id if parent.parent_token_id is None else lineage[-1].delegate_id if lineage else parent.principal_id,
            delegate_id=parent.delegate_id,
            signature=parent.signature,
            signed_payload=parent.signable_dict(),
        )
    )

    child_token = IntentToken(
        principal_id=parent.principal_id,
        delegate_id=delegate_pubkey_id,
        parent_token_id=parent.token_id,
        issued_at=now,
        expires_at=child_expires_at,
        delegation_depth=child_depth,
        scopes=child_scopes,
        constraints=child_constraints,
        lineage=lineage,
    )
    child_token.sign(delegator_keypair)
    return child_token
