"""Unit tests for the tamper-evident audit log chain."""

import json
from aletheia.log import AuditLogChain, AuditLogEntry


def test_audit_log_entry_hashing():
    """Verify single log entry seal and hash validation."""
    entry = AuditLogEntry(
        sequence=1,
        timestamp=1000.0,
        event_type="token.issued",
        principal_id="ed25519:test_principal",
        token_id="urn:uuid:test_token",
        prev_hash="0" * 64,
    )
    assert entry.entry_hash == ""
    assert entry.is_valid() is False

    entry.seal()
    assert len(entry.entry_hash) == 64
    assert entry.is_valid() is True

    # Tampering with details invalidates the entry hash
    entry.details["tampered"] = True
    assert entry.is_valid() is False


def test_chain_append_and_verify(tmp_path):
    """Verify chain creation, appending, sequential hash linking, and integrity verification."""
    log_file = tmp_path / "audit.jsonl"
    fp_file = tmp_path / "fingerprint.json"
    chain = AuditLogChain(log_file_path=log_file, fingerprint_file_path=fp_file)

    e1 = chain.append("token.issued", "principal_1", token_id="t1", details={"scope": "read"})
    e2 = chain.append("action.executed", "principal_1", token_id="t1", details={"action": "scan"})
    e3 = chain.append("token.revoked", "principal_1", token_id="t1", details={"reason": "done"})

    assert e1.sequence == 1
    assert e1.prev_hash == "0" * 64
    assert e2.sequence == 2
    assert e2.prev_hash == e1.entry_hash
    assert e3.sequence == 3
    assert e3.prev_hash == e2.entry_hash

    is_valid, err = chain.verify_integrity()
    assert is_valid is True
    assert err is None


def test_chain_tamper_detection(tmp_path):
    """Verify that tampering with an intermediate line in the log file is detected."""
    log_file = tmp_path / "audit.jsonl"
    chain = AuditLogChain(log_file_path=log_file)

    chain.append("token.issued", "p1")
    chain.append("action.executed", "p1")
    chain.append("token.revoked", "p1")

    # Read lines and tamper with line 2
    with open(log_file, "r", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f]

    lines[1]["details"]["unauthorized"] = "attack"
    with open(log_file, "w", encoding="utf-8") as f:
        for item in lines:
            f.write(json.dumps(item) + "\n")

    is_valid, err = chain.verify_integrity()
    assert is_valid is False
    assert "failed cryptographic hash verification" in err


def test_fingerprint_truncation_detection(tmp_path):
    """Verify that truncating the log file is caught by the separate fingerprint."""
    log_file = tmp_path / "audit.jsonl"
    fp_file = tmp_path / "fingerprint.json"
    chain = AuditLogChain(log_file_path=log_file, fingerprint_file_path=fp_file)

    chain.append("e1", "p1")
    chain.append("e2", "p1")
    chain.append("e3", "p1")

    # Truncate the last entry from the log file
    with open(log_file, "r", encoding="utf-8") as f:
        lines = f.readlines()

    with open(log_file, "w", encoding="utf-8") as f:
        f.writelines(lines[:-1])

    is_valid, err = chain.verify_integrity()
    assert is_valid is False
    assert "Fingerprint mismatch" in err or "Fingerprint sequence mismatch" in err
