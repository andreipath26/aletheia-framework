"""Read the installed WHAXON application's core diagnostic report."""
import hashlib
import json
import subprocess

from aletheia.ipp.crypto import canonical_json_bytes
from aletheia.ipp.registry import RevocationRegistry
from aletheia.ipp.token import IntentToken
from aletheia.log import AuditLogChain


def read_whaxon_doctor(token: IntentToken, registry: RevocationRegistry,
                       audit: AuditLogChain) -> dict:
    allowed, reason = registry.validate_token(token, required_scope="whaxon:doctor:read")
    if not allowed:
        audit.append("policy.denied", token.principal_id, token.token_id, {"reason": reason})
        raise PermissionError(reason)
    command = ["whaxon", "doctor", "--json", "--core-only"]
    proc = subprocess.run(command, capture_output=True, timeout=60, check=False)
    if proc.returncode not in (0, 1):
        raise RuntimeError(f"WHAXON doctor exited with status {proc.returncode}")
    report = json.loads(proc.stdout)
    if not isinstance(report, dict) or report.get("overall_status") not in {
        "READY", "DEGRADED", "BLOCKED"
    } or not isinstance(report.get("dependencies"), list):
        raise ValueError("Invalid WHAXON doctor report")
    if (proc.returncode == 1) != (report["overall_status"] == "BLOCKED"):
        raise ValueError("WHAXON exit status disagrees with its report")
    digest = hashlib.sha256(canonical_json_bytes(report)).hexdigest()
    entry = audit.append("whaxon.doctor.read", token.principal_id, token.token_id,
                         {"report_sha256": digest, "overall_status": report["overall_status"]})
    return {"report": report, "report_sha256": digest, "audit_hash": entry.entry_hash}
