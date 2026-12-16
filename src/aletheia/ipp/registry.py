"""Local Revocation Registry and Token Validator for the Intent Provenance Protocol (IPP).

Enables local-first, air-gapped revocation tracking and multi-tier cryptographic token validation.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from aletheia.ipp.crypto import verify_signature
from aletheia.ipp.narrowing import verify_narrowing_invariant
from aletheia.ipp.token import IntentToken


class RevocationRegistry:
    """A thread-safe local revocation registry supporting memory or SQLite storage."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._lock = threading.Lock()
        self._db_path = str(db_path) if db_path else None
        self._memory_revocations: dict[str, dict[str, Any]] = {}

        if self._db_path:
            self._init_sqlite()

    def _init_sqlite(self) -> None:
        with sqlite3.connect(self._db_path) as conn:  # type: ignore[arg-type]
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS revocations (
                    token_id TEXT PRIMARY KEY,
                    revoked_at REAL NOT NULL,
                    reason TEXT
                )
                """
            )
            conn.commit()

    def revoke(self, token_id: str, reason: str = "") -> None:
        """Revokes a token locally."""
        now = time.time()
        with self._lock:
            self._memory_revocations[token_id] = {
                "token_id": token_id,
                "revoked_at": now,
                "reason": reason,
            }
            if self._db_path:
                with sqlite3.connect(self._db_path) as conn:
                    conn.execute(
                        "INSERT OR REPLACE INTO revocations (token_id, revoked_at, reason) VALUES (?, ?, ?)",
                        (token_id, now, reason),
                    )
                    conn.commit()

    def is_revoked(self, token_id: str) -> bool:
        """Checks if a single token ID is in the revocation registry."""
        with self._lock:
            if token_id in self._memory_revocations:
                return True
            if self._db_path:
                with sqlite3.connect(self._db_path) as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT 1 FROM revocations WHERE token_id = ?", (token_id,))
                    return cur.fetchone() is not None
            return False

    def is_token_or_ancestor_revoked(self, token: IntentToken) -> tuple[bool, str | None]:
        """Checks if the token itself or any ancestor in its lineage chain has been revoked."""
        if self.is_revoked(token.token_id):
            return True, f"Token {token.token_id} has been revoked."

        for entry in token.lineage:
            if self.is_revoked(entry.token_id):
                return True, f"Ancestor token {entry.token_id} in lineage chain has been revoked."

        return False, None

    def validate_token(
        self,
        token: IntentToken,
        expected_principal_id: str | None = None,
        required_scope: str | None = None,
        expected_delegate_id: str | None = None,
        current_time: float | None = None,
    ) -> tuple[bool, str | None]:
        """Performs comprehensive validation on an IntentToken:
        1. Temporal validity (issued_at <= now <= expires_at)
        2. Revocation status (token and all lineage ancestors)
        3. Cryptographic signature verification
        4. Principal identity verification (if specified)
        5. Required scope presence (if specified)
        """
        now = time.time() if current_time is None else current_time

        # 1. Temporal validity
        if token.is_expired(now):
            return False, f"Token {token.token_id} has expired (expires_at={token.expires_at}, now={now})."

        # 2. Revocation check
        revoked, reason = self.is_token_or_ancestor_revoked(token)
        if revoked:
            return False, reason

        # 3. Principal match
        if expected_principal_id and token.principal_id != expected_principal_id:
            return (
                False,
                f"Token principal {token.principal_id} does not match expected {expected_principal_id}.",
            )

        # 4. Scope check
        if required_scope and required_scope not in token.scopes:
            return (
                False,
                f"Token does not grant required scope '{required_scope}'. Granted: {token.scopes}.",
            )

        if expected_delegate_id and token.delegate_id != expected_delegate_id:
            return False, "Token delegate does not match the intended recipient."

        # Verify the full issuer chain. A delegated signature is only meaningful
        # when each ancestor payload and signer is authenticated and linked.
        if token.parent_token_id is None:
            if token.lineage:
                return False, "Root token must not contain delegated lineage."
            if not token.verify_signature(expected_signer_pubkey=token.principal_id):
                return False, f"Token {token.token_id} failed cryptographic signature verification."
            return True, None

        if not token.lineage:
            return False, "Delegated token is missing its verifiable lineage."

        previous: IntentToken | None = None
        for entry in token.lineage:
            payload = entry.signed_payload
            if not payload or payload.get("token_id") != entry.token_id:
                return False, "Lineage entry is missing its signed token payload."
            if payload.get("principal_id") != token.principal_id:
                return False, "Lineage principal does not match the token principal."
            if payload.get("delegate_id") != entry.delegate_id:
                return False, "Lineage delegate does not match the signed payload."
            expected_issuer = token.principal_id if previous is None else previous.delegate_id
            if entry.issuer_id != expected_issuer:
                return False, "Lineage issuer does not match the preceding authorized delegate."
            if not verify_signature(entry.issuer_id, payload, entry.signature):
                return False, f"Ancestor token {entry.token_id} failed signature verification."
            try:
                ancestor = IntentToken(**{**payload, "signature": entry.signature})
            except Exception as exc:
                return False, f"Invalid lineage token payload: {exc}"
            if ancestor.parent_token_id != (previous.token_id if previous else None):
                return False, "Lineage parent links are incomplete or inconsistent."
            if previous is not None:
                narrowed, reason = verify_narrowing_invariant(
                    parent=previous,
                    child_scopes=ancestor.scopes,
                    child_expires_at=ancestor.expires_at,
                    child_delegation_depth=ancestor.delegation_depth,
                    child_constraints=ancestor.constraints,
                )
                if not narrowed:
                    return False, f"Ancestor delegation violated narrowing: {reason}"
            previous = ancestor

        assert previous is not None
        if token.parent_token_id != previous.token_id:
            return False, "Token parent does not match the final lineage entry."
        narrowed, reason = verify_narrowing_invariant(
            parent=previous,
            child_scopes=token.scopes,
            child_expires_at=token.expires_at,
            child_delegation_depth=token.delegation_depth,
            child_constraints=token.constraints,
        )
        if not narrowed:
            return False, f"Token delegation violated narrowing: {reason}"
        if not token.verify_signature(expected_signer_pubkey=previous.delegate_id):
            return False, f"Token {token.token_id} failed cryptographic signature verification."

        return True, None
