"""Intent Provenance Protocol (IPP) SDK for Aletheia Framework."""

from aletheia.ipp.crypto import KeyPair, canonical_json_bytes, verify_signature
from aletheia.ipp.narrowing import (
    NarrowingViolationError,
    delegate_token,
    verify_narrowing_invariant,
)
from aletheia.ipp.registry import RevocationRegistry
from aletheia.ipp.token import Constraints, IntentToken, LineageEntry, create_root_token

__all__ = [
    "Constraints",
    "IntentToken",
    "KeyPair",
    "LineageEntry",
    "NarrowingViolationError",
    "RevocationRegistry",
    "canonical_json_bytes",
    "create_root_token",
    "delegate_token",
    "verify_narrowing_invariant",
    "verify_signature",
]
