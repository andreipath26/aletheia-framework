"""Intent Provenance Protocol (IPP) Token implementation.

Defines the IntentToken model, signing payloads, and delegation logic.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from aletheia.ipp.crypto import KeyPair, verify_signature


class Constraints(BaseModel):
    """Execution constraints bound to an IntentToken."""

    max_sensitivity: Literal["S1", "S2", "S3"] = Field(
        default="S2",
        description="Maximum allowed data sensitivity (S1: public, S2: internal/redacted, S3: sovereign local-only)",
    )
    allowed_targets: list[str] = Field(
        default_factory=list,
        description="Allowed URI/target glob patterns (e.g. ['local://docs/*'])",
    )
    spend_limit_cents: int = Field(
        default=0,
        description="Max spend allowance in cents for cloud API usage (0 = strictly no external paid APIs)",
        ge=0,
    )
    allow_cloud: bool = Field(
        default=False,
        description="Explicit per-token consent for external inference; sensitivity and spend limits still apply.",
    )
    custom_rules: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional domain-specific constraints",
    )


class LineageEntry(BaseModel):
    """Entry in the provenance lineage chain representing an ancestor token."""

    token_id: str
    issuer_id: str
    delegate_id: str
    signature: str
    signed_payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Exact canonical token payload signed by this ancestor.",
    )


class IntentToken(BaseModel):
    """An immutable, cryptographically signed intent token tracing back to a human principal."""

    token_id: str = Field(default_factory=lambda: f"urn:uuid:{uuid.uuid4()}")
    principal_id: str = Field(description="The root human principal public key ID (ed25519:...)")
    delegate_id: str = Field(description="The authorized subject/agent public key ID (ed25519:...)")
    parent_token_id: str | None = Field(
        default=None,
        description="None for root tokens; parent token ID if delegated",
    )
    issued_at: float = Field(default_factory=time.time)
    expires_at: float = Field(description="Epoch timestamp when this token expires")
    delegation_depth: int = Field(
        default=0,
        description="Number of remaining delegations allowed (0 means no further delegation allowed)",
        ge=0,
    )
    scopes: list[str] = Field(
        default_factory=list,
        description="Explicit list of permitted scopes/capabilities (e.g., ['documents:read'])",
    )
    constraints: Constraints = Field(default_factory=Constraints)
    signature: str = Field(default="", description="Base64 Ed25519 signature of signable content")
    lineage: list[LineageEntry] = Field(
        default_factory=list,
        description="Chain of ancestor tokens and signatures",
    )

    def signable_dict(self) -> dict[str, Any]:
        """Returns the canonical dictionary representation of the token for signing/verification."""
        data = self.model_dump(exclude={"signature"})
        # Sort scopes for deterministic canonical hashing
        data["scopes"] = sorted(data["scopes"])
        return data

    def sign(self, signer_keypair: KeyPair) -> None:
        """Signs the token with the given keypair and sets the signature."""
        self.signature = signer_keypair.sign(self.signable_dict())

    def verify_signature(self, expected_signer_pubkey: str | None = None) -> bool:
        """Verifies the token's signature against the signer public key."""
        if not self.signature:
            return False
        # If parent_token_id is None, the signer is principal_id. Otherwise, signer is previous delegate
        signer = expected_signer_pubkey or (
            self.principal_id if self.parent_token_id is None else None
        )
        if not signer:
            if self.lineage:
                signer = self.lineage[-1].delegate_id
            else:
                signer = self.principal_id
        return verify_signature(signer, self.signable_dict(), self.signature)

    def is_expired(self, current_time: float | None = None) -> bool:
        """Checks if the token has expired."""
        now = time.time() if current_time is None else current_time
        return now > self.expires_at or now < (self.issued_at - 60.0)  # 60s clock skew


def create_root_token(
    principal_keypair: KeyPair,
    delegate_pubkey_id: str,
    scopes: list[str],
    ttl_seconds: float = 3600.0,
    delegation_depth: int = 1,
    constraints: Constraints | None = None,
) -> IntentToken:
    """Creates and signs a root IntentToken issued directly by a human principal."""
    now = time.time()
    token = IntentToken(
        principal_id=principal_keypair.public_key_id,
        delegate_id=delegate_pubkey_id,
        parent_token_id=None,
        issued_at=now,
        expires_at=now + ttl_seconds,
        delegation_depth=delegation_depth,
        scopes=scopes,
        constraints=constraints or Constraints(),
        lineage=[],
    )
    token.sign(principal_keypair)
    return token
