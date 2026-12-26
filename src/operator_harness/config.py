"""Configuration boundaries for local experimental harness connections."""

from dataclasses import dataclass, field as dataclass_field
import json
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class NanoKvmCredentials:
    username: str = dataclass_field(repr=False)
    password: str = dataclass_field(repr=False)

    def __post_init__(self) -> None:
        if not self.username:
            raise ValueError("NanoKVM username must not be empty")
        if not self.password:
            raise ValueError("NanoKVM password must not be empty")


@dataclass(frozen=True, slots=True)
class NanoKvmConnectionConfig:
    base_url: str
    credentials_file: Path

    def __post_init__(self) -> None:
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("NanoKVM base_url must use HTTP or HTTPS")
        object.__setattr__(self, "credentials_file", Path(self.credentials_file))


def load_nanokvm_credentials(path: Path) -> NanoKvmCredentials:
    """Load local credentials when a NanoKVM connection is established."""
    with Path(path).open(encoding="utf-8") as credentials_file:
        value: Any = json.load(credentials_file)

    if not isinstance(value, dict):
        raise ValueError("NanoKVM credentials must be a JSON object")

    username = value.get("username")
    password = value.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        raise ValueError("NanoKVM credentials require string username and password fields")

    return NanoKvmCredentials(username=username, password=password)
