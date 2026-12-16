"""Tamper-Evident Audit Log Chain.

Implements a cryptographic hash chain for all actions, decisions, and token events,
aligning with EU AI Act Article 12 (record-keeping) and GDPR Articles 5 & 32.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
import portalocker

from aletheia.ipp.crypto import canonical_json_bytes

GENESIS_HASH = "0" * 64
_REDACTED = "[REDACTED]"
_SENSITIVE_KEYS = {
    "authorization", "cookie", "set-cookie", "password", "passwd", "secret",
    "api_key", "apikey", "access_token", "refresh_token", "credential", "token",
    "bearer", "private_key", "privatekey",
}
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[^\s,;]+")


def _redact(value: Any, key: str = "") -> Any:
    normalized_key = key.lower().replace("-", "_")
    if normalized_key in _SENSITIVE_KEYS or normalized_key.endswith("_secret") or normalized_key.endswith("_token"):
        return _REDACTED
    if isinstance(value, dict):
        return {str(k): _redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str):
        return _BEARER_PATTERN.sub("Bearer " + _REDACTED, _JWT_PATTERN.sub(_REDACTED, value))
    return value


class AuditLogEntry(BaseModel):
    """An immutable entry within the tamper-evident cryptographic log chain."""

    entry_id: str = Field(default_factory=lambda: f"urn:uuid:{uuid.uuid4()}")
    sequence: int = Field(description="Strictly increasing integer sequence number")
    timestamp: float = Field(default_factory=time.time)
    event_type: str = Field(description="Categorical event type (e.g., 'token.issued', 'action.executed')")
    principal_id: str = Field(description="Human principal ID initiating or authorizing this event")
    token_id: str | None = Field(default=None, description="Bound IPP token ID, if applicable")
    details: dict[str, Any] = Field(default_factory=dict, description="Structured event payload")
    prev_hash: str = Field(description="SHA-256 hash of the preceding entry in the chain")
    entry_hash: str = Field(default="", description="SHA-256 hash of this entry's canonical content")

    def signable_dict(self) -> dict[str, Any]:
        """Returns the canonical dictionary representation excluding entry_hash."""
        return self.model_dump(exclude={"entry_hash"})

    def compute_hash(self) -> str:
        """Computes deterministic SHA-256 hex digest of this entry."""
        canonical_bytes = canonical_json_bytes(self.signable_dict())
        return hashlib.sha256(canonical_bytes).hexdigest()

    def seal(self) -> None:
        """Seals the entry by calculating its entry_hash."""
        self.entry_hash = self.compute_hash()

    def is_valid(self) -> bool:
        """Verifies if entry_hash accurately matches the canonical payload."""
        return bool(self.entry_hash) and self.entry_hash == self.compute_hash()


class AuditLogChain:
    """Manages the append-only cryptographic hash chain with separate fingerprint storage."""

    def __init__(
        self,
        log_file_path: str | Path,
        fingerprint_file_path: str | Path | None = None,
        retention_days: float | None = None,
    ) -> None:
        if retention_days is not None:
            raise ValueError("Audit-chain pruning is unsupported because deleting entries breaks chain verification.")
        self._lock = threading.Lock()
        self.log_path = Path(log_file_path)
        self.fingerprint_path = (
            Path(fingerprint_file_path)
            if fingerprint_file_path
            else self.log_path.with_suffix(".fingerprint.json")
        )
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.fingerprint_path.parent.mkdir(parents=True, exist_ok=True)

        self._last_hash = GENESIS_HASH
        self._last_sequence = 0
        self._load_state()

    def _load_state(self) -> None:
        """Loads state only after validating every existing entry and fingerprint."""
        if not self.log_path.exists() or self.log_path.stat().st_size == 0:
            return
        expected_prev_hash = GENESIS_HASH
        expected_sequence = 1
        last_entry: AuditLogEntry | None = None
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                if not line.strip():
                    continue
                try:
                    entry = AuditLogEntry(**json.loads(line))
                except Exception as exc:
                    raise ValueError(f"Audit log line {line_num} is invalid: {exc}") from exc
                if entry.sequence != expected_sequence or entry.prev_hash != expected_prev_hash or not entry.is_valid():
                    raise ValueError(f"Audit log chain is invalid at line {line_num}; refusing to append.")
                last_entry = entry
                expected_prev_hash = entry.entry_hash
                expected_sequence += 1
        if last_entry is not None and self.fingerprint_path.exists():
            try:
                fingerprint = json.loads(self.fingerprint_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise ValueError(f"Audit fingerprint is unreadable: {exc}") from exc
            if fingerprint.get("latest_hash") != last_entry.entry_hash or fingerprint.get("sequence") != last_entry.sequence:
                raise ValueError("Audit fingerprint does not match the verified log tail; refusing to append.")
        if last_entry is not None:
            self._last_hash = last_entry.entry_hash
            self._last_sequence = last_entry.sequence

    def append(
        self,
        event_type: str,
        principal_id: str,
        token_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        """Creates, chains, seals, and writes a new audit entry."""
        with self._lock:
            with portalocker.Lock(str(self.log_path) + ".lock", mode="a", timeout=10):
                self._load_state()
                next_seq = self._last_sequence + 1
                entry = AuditLogEntry(
                    sequence=next_seq,
                    timestamp=time.time(),
                    event_type=event_type,
                    principal_id=principal_id,
                    token_id=token_id,
                    details=_redact(details or {}),
                    prev_hash=self._last_hash,
                )
                entry.seal()
                with open(self.log_path, "a", encoding="utf-8") as f:
                    f.write(entry.model_dump_json() + "\n")
                    f.flush()
                    os.fsync(f.fileno())
                fingerprint = {
                    "sequence": entry.sequence,
                    "latest_hash": entry.entry_hash,
                    "timestamp": entry.timestamp,
                    "entry_id": entry.entry_id,
                }
                tmp_fingerprint = self.fingerprint_path.with_suffix(".tmp")
                with open(tmp_fingerprint, "w", encoding="utf-8") as f:
                    json.dump(fingerprint, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                tmp_fingerprint.replace(self.fingerprint_path)
                self._last_hash = entry.entry_hash
                self._last_sequence = entry.sequence
                return entry

    def verify_integrity(self) -> tuple[bool, str | None]:
        """Re-verifies the entire chain from genesis to the latest entry and checks against the fingerprint.

        Returns:
            (True, None) if verified.
            (False, error_reason) if any tampering or broken link is found.
        """
        with self._lock:
            with portalocker.Lock(str(self.log_path) + ".lock", mode="a", timeout=10):
                return self._verify_integrity_unlocked()

    def _verify_integrity_unlocked(self) -> tuple[bool, str | None]:
        if not self.log_path.exists() or self.log_path.stat().st_size == 0:
            return True, None

        expected_prev_hash = GENESIS_HASH
        expected_sequence = 1
        last_entry: AuditLogEntry | None = None

        with open(self.log_path, "r", encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    entry = AuditLogEntry(**data)
                except Exception as exc:
                    return False, f"Line {line_num} corrupted: {exc}"
                if entry.sequence != expected_sequence:
                    return False, f"Sequence gap at line {line_num}: expected {expected_sequence}, got {entry.sequence}"
                if entry.prev_hash != expected_prev_hash:
                    return False, f"Broken chain link at sequence {entry.sequence}: prev_hash mismatch."
                if not entry.is_valid():
                    return False, f"Entry {entry.entry_id} (seq {entry.sequence}) failed cryptographic hash verification."
                expected_prev_hash = entry.entry_hash
                expected_sequence += 1
                last_entry = entry

        if last_entry and self.fingerprint_path.exists():
            try:
                fp = json.loads(self.fingerprint_path.read_text(encoding="utf-8"))
                if fp.get("latest_hash") != last_entry.entry_hash:
                    return False, f"Fingerprint mismatch: log latest {last_entry.entry_hash} != fingerprint {fp.get('latest_hash')}"
                if fp.get("sequence") != last_entry.sequence:
                    return False, f"Fingerprint sequence mismatch: log {last_entry.sequence} != fingerprint {fp.get('sequence')}"
            except Exception as exc:
                return False, f"Failed reading fingerprint file: {exc}"
        return True, None
