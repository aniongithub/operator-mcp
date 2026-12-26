from pathlib import Path

import pytest

from operator_harness import (
    ModelServiceConfig,
    NanoKvmConnectionConfig,
    NanoKvmCredentials,
    load_nanokvm_credentials,
)


def test_model_service_rejects_public_hosts() -> None:
    with pytest.raises(ValueError):
        ModelServiceConfig(base_url="https://example.com/v1")


def test_nanokvm_connection_config_keeps_only_the_secrets_path() -> None:
    config = NanoKvmConnectionConfig()

    assert config.secrets_file == Path("secrets.json")
    assert not hasattr(config, "hostname")
    assert not hasattr(config, "username")
    assert not hasattr(config, "password")


def test_credentials_load_explicitly_and_are_redacted(tmp_path: Path) -> None:
    secrets_file = tmp_path / "secrets.json"
    secrets_file.write_text(
        '{"hostname": "local-host", "username": "local-user", '
        '"password": "local-secret"}',
        encoding="utf-8",
    )

    credentials = load_nanokvm_credentials(secrets_file)

    assert credentials == NanoKvmCredentials(
        hostname="local-host",
        username="local-user",
        password="local-secret",
    )
    assert "local-host" not in repr(credentials)
    assert "local-user" not in repr(credentials)
    assert "local-secret" not in repr(credentials)


@pytest.mark.parametrize(
    "value",
    [
        "[]",
        "{}",
        '{"hostname": "host", "username": 1, "password": "secret"}',
    ],
)
def test_credentials_reject_invalid_shapes_without_echoing_values(
    tmp_path: Path, value: str
) -> None:
    secrets_file = tmp_path / "secrets.json"
    secrets_file.write_text(value, encoding="utf-8")

    with pytest.raises(ValueError) as error:
        load_nanokvm_credentials(secrets_file)

    assert "sensitive-host-value" not in str(error.value)
    assert "sensitive-password-value" not in str(error.value)
