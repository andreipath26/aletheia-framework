"""Command-line interface for Aletheia Framework."""

from __future__ import annotations

import argparse
import json
import os
import sys
import subprocess
from pathlib import Path

from aletheia import __version__
from aletheia.ipp import KeyPair, RevocationRegistry, create_root_token
from aletheia.acp.diagnostics import read_whaxon_doctor
from aletheia.advisor import AletheiaAdvisor
from aletheia.ingestion import LocalIndexer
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

    advise = subparsers.add_parser("advise", help="Ask KILN a question about local notes")
    advise.add_argument("notes", type=Path)
    advise.add_argument("question")
    advise.add_argument("--model", required=True, help="Active local KILN model")
    advise.add_argument("--port", type=int, default=11435)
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

    if args.command in {"advise", "whaxon-doctor"}:
        try:
            principal = KeyPair.from_private_bytes(bytes.fromhex(args.key.read_text().strip()))
            agent = KeyPair.generate()
            audit = AuditLogChain(args.audit)
            registry = RevocationRegistry()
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
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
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
