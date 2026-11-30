"""Tamper-Evident Audit Log Chain.

Implements a cryptographic hash chain for all actions, decisions, and token events,
aligning with EU AI Act Article 12 (record-keeping) and GDPR Articles 5 & 32.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from aletheia.ipp.crypto import canonical_json_bytes

GENESIS_HASH = "0" * 64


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
        self._lock = threading.Lock()
        self.log_path = Path(log_file_path)
        self.fingerprint_path = (
            Path(fingerprint_file_path)
            if fingerprint_file_path
            else self.log_path.with_suffix(".fingerprint.json")
        )
        self.retention_days = retention_days

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.fingerprint_path.parent.mkdir(parents=True, exist_ok=True)

        self._last_hash = GENESIS_HASH
        self._last_sequence = 0
        self._load_state()

    def _load_state(self) -> None:
        """Initializes chain state from the existing log file, if present."""
        if not self.log_path.exists() or self.log_path.stat().st_size == 0:
            return

        with open(self.log_path, "r", encoding="utf-8") as f:
            last_line = None
            for line in f:
                line = line.strip()
                if line:
                    last_line = line

            if last_line:
                data = json.loads(last_line)
                entry = AuditLogEntry(**data)
                self._last_hash = entry.entry_hash
                self._last_sequence = entry.sequence

    def append(
        self,
        event_type: str,
        principal_id: str,
        token_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        """Creates, chains, seals, and writes a new audit entry."""
        with self._lock:
            next_seq = self._last_sequence + 1
            entry = AuditLogEntry(
                sequence=next_seq,
                timestamp=time.time(),
                event_type=event_type,
                principal_id=principal_id,
                token_id=token_id,
                details=details or {},
                prev_hash=self._last_hash,
            )
            entry.seal()

            # Append to log file
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(entry.model_dump_json() + "\n")
                f.flush()
                os.fsync(f.fileno())

            # Update latest fingerprint file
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
                    except Exception as e:
                        return False, f"Line {line_num} corrupted: {e}"

                    if entry.sequence != expected_sequence:
                        return (
                            False,
                            f"Sequence gap at line {line_num}: expected {expected_sequence}, got {entry.sequence}",
                        )

                    if entry.prev_hash != expected_prev_hash:
                        return (
                            False,
                            f"Broken chain link at sequence {entry.sequence}: prev_hash mismatch.",
                        )

                    if not entry.is_valid():
                        return (
                            False,
                            f"Entry {entry.entry_id} (seq {entry.sequence}) failed cryptographic hash verification.",
                        )

                    expected_prev_hash = entry.entry_hash
                    expected_sequence += 1
                    last_entry = entry

            # Verify against fingerprint file if present
            if last_entry and self.fingerprint_path.exists():
                try:
                    with open(self.fingerprint_path, "r", encoding="utf-8") as f:
                        fp = json.load(f)
                    if fp.get("latest_hash") != last_entry.entry_hash:
                        return (
                            False,
                            f"Fingerprint mismatch: log latest {last_entry.entry_hash} != fingerprint {fp.get('latest_hash')}",
                        )
                    if fp.get("sequence") != last_entry.sequence:
                        return (
                            False,
                            f"Fingerprint sequence mismatch: log {last_entry.sequence} != fingerprint {fp.get('sequence')}",
                        )
                except Exception as e:
                    return False, f"Failed reading fingerprint file: {e}"

            return True, None
