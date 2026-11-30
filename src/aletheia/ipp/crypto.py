"""Cryptographic utilities for the Intent Provenance Protocol (IPP).

Implements Ed25519 signing and verification with canonical JSON serialization.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519


def canonical_json_bytes(data: dict[str, Any]) -> bytes:
    """Serializes a dictionary to canonical deterministic JSON bytes (RFC 8785 subset)."""
    return json.dumps(
        data,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")


class KeyPair:
    """Manages an Ed25519 asymmetric key pair."""

    def __init__(self, private_key: ed25519.Ed25519PrivateKey) -> None:
        self._private_key = private_key
        self._public_key = private_key.public_key()

    @classmethod
    def generate(cls) -> KeyPair:
        """Generates a new random Ed25519 key pair."""
        return cls(ed25519.Ed25519PrivateKey.generate())

    @classmethod
    def from_private_bytes(cls, raw_bytes: bytes) -> KeyPair:
        """Imports key pair from 32-byte raw private key seed."""
        return cls(ed25519.Ed25519PrivateKey.from_private_bytes(raw_bytes))

    @property
    def public_key_base64(self) -> str:
        """Returns the public key encoded in URL-safe base64."""
        raw_pub = self._public_key.public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        return base64.urlsafe_b64encode(raw_pub).decode("ascii").rstrip("=")

    @property
    def public_key_id(self) -> str:
        """Returns standard IPP principal ID identifier string."""
        return f"ed25519:{self.public_key_base64}"

    def sign(self, data: bytes | dict[str, Any]) -> str:
        """Signs raw bytes or a dictionary using Ed25519 and returns base64 signature."""
        if isinstance(data, dict):
            payload = canonical_json_bytes(data)
        else:
            payload = data
        sig = self._private_key.sign(payload)
        return base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")


def verify_signature(
    public_key_str: str,
    data: bytes | dict[str, Any],
    signature_base64: str,
) -> bool:
    """Verifies an Ed25519 signature against a public key identifier or raw base64 public key."""
    if public_key_str.startswith("ed25519:"):
        raw_key_b64 = public_key_str.split(":", 1)[1]
    else:
        raw_key_b64 = public_key_str

    # Restore base64 padding if needed
    rem = len(raw_key_b64) % 4
    if rem:
        raw_key_b64 += "=" * (4 - rem)

    raw_sig_b64 = signature_base64
    sig_rem = len(raw_sig_b64) % 4
    if sig_rem:
        raw_sig_b64 += "=" * (4 - sig_rem)

    try:
        pub_bytes = base64.urlsafe_b64decode(raw_key_b64.encode("ascii"))
        sig_bytes = base64.urlsafe_b64decode(raw_sig_b64.encode("ascii"))
        public_key = ed25519.Ed25519PublicKey.from_public_bytes(pub_bytes)

        if isinstance(data, dict):
            payload = canonical_json_bytes(data)
        else:
            payload = data

        public_key.verify(sig_bytes, payload)
        return True
    except (ValueError, InvalidSignature):
        return False
