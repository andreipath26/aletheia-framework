"""Command-line interface for Aletheia Framework."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from aletheia import __version__
from aletheia.ipp import KeyPair, RevocationRegistry, create_root_token
from aletheia.acp.diagnostics import read_whaxon_doctor
from aletheia.advisor import AletheiaAdvisor
from aletheia.ingestion import LocalIndexer, build_json_canvas, render_markdown_template, run_saved_view
from aletheia.providers.kiln import KILNClient
from aletheia.log import AuditLogChain


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aletheia",
        description="Aletheia Framework — Governed, local-first personal AI advisor.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"aletheia {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # keygen
    keygen_p = subparsers.add_parser("keygen", help="Generate an Ed25519 keypair for IPP")
    keygen_p.add_argument(
        "--output",
        "-o",
        type=str,
        help="Optional file path to save private key seed (hex)",
    )

    # log
    log_p = subparsers.add_parser("log", help="Tamper-evident audit log utilities")
    log_sub = log_p.add_subparsers(dest="log_command", help="Log subcommands")
    verify_p = log_sub.add_parser("verify", help="Verify cryptographic integrity of an audit log file")
    verify_p.add_argument("file", type=str, help="Path to audit.jsonl log file")

    token_p = subparsers.add_parser("token", help="Manage locally revoked IPP tokens")
    token_sub = token_p.add_subparsers(dest="token_command")
    revoke_p = token_sub.add_parser("revoke", help="Persistently revoke an IPP token")
    revoke_p.add_argument("token_id")
    revoke_p.add_argument("--reason", default="Operator revocation")
    revoke_p.add_argument("--key", type=Path, required=True, help="Operator private key seed file")
    revoke_p.add_argument("--audit", type=Path, required=True, help="Local audit JSONL path")

    advise = subparsers.add_parser("advise", help="Ask KILN a question about local notes")
    advise.add_argument("notes", type=Path)
    advise.add_argument("question")
    advise.add_argument("--model", required=True, help="Active local KILN model")
    advise.add_argument("--port", type=int, default=11435)
    canvas = subparsers.add_parser("canvas", help="Export an Obsidian-compatible JSON Canvas knowledge graph")
    canvas.add_argument("notes", type=Path)
    canvas.add_argument("--output", type=Path, required=True, help="Output .canvas file path")
    canvas.add_argument("--key", type=Path, required=True, help="Operator's keygen seed file")
    canvas.add_argument("--audit", type=Path, required=True, help="Local audit JSONL path")
    view = subparsers.add_parser("view", help="Run a safe saved Obsidian Base view over local notes")
    view.add_argument("base_file", type=Path)
    view.add_argument("notes", type=Path)
    view.add_argument("--name", help="View name inside the Base file")
    view.add_argument("--key", type=Path, required=True, help="Operator's keygen seed file")
    view.add_argument("--audit", type=Path, required=True, help="Local audit JSONL path")
    render = subparsers.add_parser("render", help="Render a safe Markdown template from JSON data")
    render.add_argument("template_file", type=Path)
    render.add_argument("data_file", type=Path, help="JSON object with template values")
    render.add_argument("--output", type=Path, required=True)
    render.add_argument("--key", type=Path, required=True, help="Operator's keygen seed file")
    render.add_argument("--audit", type=Path, required=True, help="Local audit JSONL path")
    doctor = subparsers.add_parser("whaxon-doctor", help="Read installed WHAXON core diagnostics")
    for command in (advise, doctor):
        command.add_argument("--key", type=Path, required=True, help="Operator's keygen seed file")
        command.add_argument("--audit", type=Path, required=True, help="Local audit JSONL path")

    return parser


def handle_keygen(args: argparse.Namespace) -> int:
    kp = KeyPair.generate()
    print("Generated new Ed25519 KeyPair for IPP:")
    print(f"Principal / Delegate ID: {kp.public_key_id}")
    if args.output:
        raw_seed = kp._private_key.private_bytes_raw()
        out_path = Path(args.output)
        try:
            fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            print(f"Key file already exists: {out_path}", file=sys.stderr)
            return 1
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(raw_seed.hex())
        print(f"Private key saved to {out_path}")
    return 0


def handle_log_verify(args: argparse.Namespace) -> int:
    log_path = Path(args.file)
    if not log_path.exists():
        print(f"Error: Log file '{log_path}' does not exist.", file=sys.stderr)
        return 1

    chain = AuditLogChain(log_file_path=log_path)
    is_valid, err = chain.verify_integrity()
    if is_valid:
        print(f"SUCCESS: Audit log chain at '{log_path}' is cryptographically intact and verified.")
        return 0
    else:
        print(f"FAILURE: Audit log chain integrity violation: {err}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "token" and args.token_command == "revoke":
        try:
            principal = KeyPair.from_private_bytes(bytes.fromhex(args.key.read_text().strip()))
            audit = AuditLogChain(args.audit)
            valid, reason = audit.verify_integrity()
            if not valid:
                raise ValueError(reason)
            registry_path = args.audit.with_suffix(".revocations.sqlite3")
            registry = RevocationRegistry(registry_path)
            registry.revoke(args.token_id, args.reason)
            revocation_claim = {"revoked_token_id": args.token_id, "reason": args.reason}
            entry = audit.append(
                "token.revoked",
                principal.public_key_id,
                details={**revocation_claim, "operator_signature": principal.sign(revocation_claim)},
            )
            valid, reason = audit.verify_integrity()
            if not valid:
                raise ValueError(reason)
            print(json.dumps({"token_id": args.token_id, "audit_hash": entry.entry_hash}))
            return 0
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if args.command in {"canvas", "view", "render"}:
        try:
            principal = KeyPair.from_private_bytes(bytes.fromhex(args.key.read_text().strip()))
            agent = KeyPair.generate()
            audit = AuditLogChain(args.audit)
            valid, reason = audit.verify_integrity()
            if not valid:
                raise ValueError(reason)
            registry = RevocationRegistry(args.audit.with_suffix(".revocations.sqlite3"))
            operation_scope = "knowledge:view" if args.command == "view" else "knowledge:export"
            token = create_root_token(
                principal, agent.public_key_id,
                scopes=["documents:read", operation_scope], ttl_seconds=120,
            )
            allowed, reason = registry.validate_token(
                token, required_scope=operation_scope, expected_delegate_id=agent.public_key_id,
            )
            if not allowed:
                raise PermissionError(reason)
            if args.command == "canvas":
                indexer = LocalIndexer(args.notes)
                if not args.notes.is_dir():
                    raise ValueError("Notes path must be a directory.")
                indexer.index()
                canvas_data = build_json_canvas(indexer)
                args.output.parent.mkdir(parents=True, exist_ok=True)
                serialized = json.dumps(canvas_data, ensure_ascii=False, indent=2) + "\n"
                args.output.write_text(serialized, encoding="utf-8")
                operation = "knowledge.canvas_exported"
                details = {"output": str(args.output), "sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest(),
                           "nodes": len(canvas_data["nodes"]), "edges": len(canvas_data["edges"])}
                output = {"output": str(args.output), "nodes": len(canvas_data["nodes"]), "edges": len(canvas_data["edges"])}
            else:
                if args.command == "view":
                    indexer = LocalIndexer(args.notes)
                    if not args.notes.is_dir():
                        raise ValueError("Notes path must be a directory.")
                    indexer.index()
                    output = run_saved_view(args.base_file, indexer, args.name)
                    serialized = json.dumps(output, ensure_ascii=False, default=str)
                    operation = "knowledge.saved_view_run"
                    details = {"base_file": str(args.base_file), "view": output["name"],
                               "rows": len(output["rows"]), "result_sha256": hashlib.sha256(serialized.encode("utf-8")).hexdigest()}
                else:
                    data = json.loads(args.data_file.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("Template data must be a JSON object.")
                    output_text = render_markdown_template(args.template_file.read_text(encoding="utf-8"), data)
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(output_text, encoding="utf-8")
                    output = {"output": str(args.output), "sha256": hashlib.sha256(output_text.encode("utf-8")).hexdigest()}
                    operation = "knowledge.template_rendered"
                    details = output.copy()
            entry = audit.append(operation, principal.public_key_id, token.token_id, details)
            output["audit_hash"] = entry.entry_hash
            print(json.dumps(output, ensure_ascii=False, default=str))
            return 0
        except (OSError, ValueError, RuntimeError, PermissionError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if args.command in {"advise", "whaxon-doctor"}:
        try:
            principal = KeyPair.from_private_bytes(bytes.fromhex(args.key.read_text().strip()))
            agent = KeyPair.generate()
            audit = AuditLogChain(args.audit)
            registry = RevocationRegistry(args.audit.with_suffix(".revocations.sqlite3"))
            valid, reason = audit.verify_integrity()
            if not valid:
                raise ValueError(reason)
            scopes = (["documents:read", "query:advise"] if args.command == "advise"
                      else ["whaxon:doctor:read"])
            token = create_root_token(principal, agent.public_key_id, scopes=scopes, ttl_seconds=120)
            if args.command == "advise":
                if not 1 <= args.port <= 65535:
                    raise ValueError("Invalid KILN port")
                indexer = LocalIndexer(args.notes)
                if not args.notes.is_dir() or not indexer.index() or not indexer.retrieve(args.question):
                    raise ValueError("No matching local notes")
                provider = KILNClient(base_url=f"http://127.0.0.1:{args.port}")
                advisor = AletheiaAdvisor(agent, provider, audit, registry)
                result = advisor.advise(args.question, token, indexer, model=args.model).model_dump()
            else:
                result = read_whaxon_doctor(token, registry, audit)
            valid, reason = audit.verify_integrity()
            if not valid:
                raise ValueError(reason)
            print(json.dumps(result, ensure_ascii=False))
            return 0
        except (OSError, ValueError, RuntimeError, PermissionError, subprocess.TimeoutExpired) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    if args.command == "keygen":
        return handle_keygen(args)

    if args.command == "log":
        if args.log_command == "verify":
            return handle_log_verify(args)
        parser.parse_args(["log", "--help"])
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
