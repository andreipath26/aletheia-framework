"""Verify artifacts produced by the two installed CLI commands on the public fixture."""
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
doctor = json.loads((root / "doctor.json").read_text())
answer = json.loads((root / "answer.json").read_text())
events = [json.loads(row) for row in (root / "audit.jsonl").read_text().splitlines()]
report = json.dumps(doctor["report"], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
digest = hashlib.sha256(report.encode()).hexdigest()
assert events[0]["event_type"] == "whaxon.doctor.read"
assert events[0]["entry_hash"] == doctor["audit_hash"]
assert events[0]["details"]["report_sha256"] == digest == doctor["report_sha256"]
assert doctor["report"]["dependencies"]
assert len(events) == 2 and events[1]["event_type"] == "query.advised"
assert events[1]["entry_hash"] == answer["audit_hash"]
assert "juniper" in answer["answer"].lower(), answer["answer"]
assert answer["citations"][0]["relative_path"] == "project.txt"
assert answer["citations"][0]["line_start"] == answer["citations"][0]["line_end"] == 1
assert "Juniper" in answer["citations"][0]["excerpt"]
