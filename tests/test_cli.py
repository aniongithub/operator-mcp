from pathlib import Path

from operator_harness.cli import main


def test_inspect_connection_emits_no_loaded_values(
    tmp_path: Path, capsys
) -> None:
    secrets_file = tmp_path / "secrets.json"
    secrets_file.write_text(
        '{"hostname": "private-host", "username": "private-user", '
        '"password": "private-password"}',
        encoding="utf-8",
    )

    result = main(["inspect-connection", "--secrets-file", str(secrets_file)])
    output = capsys.readouterr().out

    assert result == 0
    assert "no network connection was made" in output
    assert "private-host" not in output
    assert "private-user" not in output
    assert "private-password" not in output
