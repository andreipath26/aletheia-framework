"""Command-line interface for Aletheia Framework."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aletheia import __version__
from aletheia.ipp import KeyPair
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

    return parser


def handle_keygen(args: argparse.Namespace) -> int:
    kp = KeyPair.generate()
    print("Generated new Ed25519 KeyPair for IPP:")
    print(f"Principal / Delegate ID: {kp.public_key_id}")
    if args.output:
        raw_seed = kp._private_key.private_bytes_raw()
        out_path = Path(args.output)
        out_path.write_text(raw_seed.hex(), encoding="utf-8")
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
