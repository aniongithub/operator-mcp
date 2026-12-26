"""Configuration boundaries for local experimental harness connections."""

from dataclasses import dataclass, field as dataclass_field
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class NanoKvmCredentials:
    hostname: str = dataclass_field(repr=False)
    username: str = dataclass_field(repr=False)
    password: str = dataclass_field(repr=False)

    def __post_init__(self) -> None:
        if not self.hostname:
            raise ValueError("NanoKVM hostname must not be empty")
        if not self.username:
            raise ValueError("NanoKVM username must not be empty")
        if not self.password:
            raise ValueError("NanoKVM password must not be empty")


@dataclass(frozen=True, slots=True)
class NanoKvmConnectionConfig:
    secrets_file: Path = Path("secrets.json")

    def __post_init__(self) -> None:
        object.__setattr__(self, "secrets_file", Path(self.secrets_file))


def load_nanokvm_credentials(path: Path) -> NanoKvmCredentials:
    """Load local secrets when a NanoKVM connection is explicitly established."""
    with Path(path).open(encoding="utf-8") as secrets_file:
        value: Any = json.load(secrets_file)

    if not isinstance(value, dict):
        raise ValueError("NanoKVM secrets must be a JSON object")

    hostname = value.get("hostname")
    username = value.get("username")
    password = value.get("password")
    if not all(isinstance(item, str) for item in (hostname, username, password)):
        raise ValueError(
            "NanoKVM secrets require string hostname, username, and password fields"
        )

    return NanoKvmCredentials(
        hostname=hostname,
        username=username,
        password=password,
    )
