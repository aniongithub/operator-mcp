from pathlib import Path

import pytest

from operator_harness import (
    NanoKvmConnectionConfig,
    NanoKvmCredentials,
    load_nanokvm_credentials,
)


def test_nanokvm_connection_config_keeps_credentials_as_a_path() -> None:
    config = NanoKvmConnectionConfig(
        base_url="http://nanokvm.local",
        credentials_file=Path("nanokvm.credentials.json"),
    )

    assert config.credentials_file == Path("nanokvm.credentials.json")
    assert not hasattr(config, "username")
    assert not hasattr(config, "password")


def test_credentials_load_explicitly_and_are_redacted(tmp_path: Path) -> None:
    credentials_file = tmp_path / "credentials.json"
    credentials_file.write_text(
        '{"username": "local-user", "password": "local-secret"}',
        encoding="utf-8",
    )

    credentials = load_nanokvm_credentials(credentials_file)

    assert credentials == NanoKvmCredentials(
        username="local-user",
        password="local-secret",
    )
    assert "local-user" not in repr(credentials)
    assert "local-secret" not in repr(credentials)


@pytest.mark.parametrize(
    "value",
    [
        "[]",
        '{}',
        '{"username": 1, "password": "secret"}',
    ],
)
def test_credentials_reject_invalid_shapes_without_echoing_values(
    tmp_path: Path, value: str
) -> None:
    credentials_file = tmp_path / "credentials.json"
    credentials_file.write_text(value, encoding="utf-8")

    with pytest.raises(ValueError) as error:
        load_nanokvm_credentials(credentials_file)

    assert "secret" not in str(error.value)
