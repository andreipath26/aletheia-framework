"""Unit tests for the CLI entrypoint."""

from aletheia.cli import main
from aletheia.log import AuditLogChain


import pytest


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    out, _ = capsys.readouterr()
    assert "aletheia" in out


def test_cli_keygen(capsys):
    ret = main(["keygen"])
    assert ret == 0
    out, _ = capsys.readouterr()
    assert "Principal / Delegate ID: ed25519:" in out


def test_cli_log_verify(tmp_path, capsys):
    log_file = tmp_path / "test_audit.jsonl"
    chain = AuditLogChain(log_file_path=log_file)
    chain.append("test.event", "p1")

    ret = main(["log", "verify", str(log_file)])
    assert ret == 0
    out, _ = capsys.readouterr()
    assert "SUCCESS: Audit log chain" in out
