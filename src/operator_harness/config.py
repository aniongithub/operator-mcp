"""Configuration boundaries for local experimental harness connections."""

from dataclasses import dataclass, field as dataclass_field
import ipaddress
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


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
    connect_timeout_seconds: float = 10.0
    frame_timeout_seconds: float = 15.0
    settle_seconds: float = 1.0
    pointer_pixels_per_count_x: float = 1.34
    pointer_pixels_per_count_y: float = 1.34
    pointer_report_interval_seconds: float = 0.035
    pointer_viewport_left: int = 717
    pointer_viewport_top: int = 0
    pointer_viewport_width: int = 486
    pointer_viewport_height: int = 1080

    def __post_init__(self) -> None:
        object.__setattr__(self, "secrets_file", Path(self.secrets_file))
        if self.connect_timeout_seconds <= 0 or self.frame_timeout_seconds <= 0:
            raise ValueError("NanoKVM timeouts must be positive")
        if self.settle_seconds < 0:
            raise ValueError("settle_seconds must not be negative")
        if (
            self.pointer_pixels_per_count_x <= 0
            or self.pointer_pixels_per_count_y <= 0
        ):
            raise ValueError("pointer pixels-per-count must be positive")
        if self.pointer_report_interval_seconds < 0:
            raise ValueError("pointer report interval must not be negative")
        if self.pointer_viewport_left < 0 or self.pointer_viewport_top < 0:
            raise ValueError("pointer viewport origin must not be negative")
        if self.pointer_viewport_width <= 0 or self.pointer_viewport_height <= 0:
            raise ValueError("pointer viewport dimensions must be positive")


@dataclass(frozen=True, slots=True)
class ModelServiceConfig:
    base_url: str = "http://model:8000/v1"
    model: str = "ui-tars"
    api_key: str = dataclass_field(default="local", repr=False)
    timeout_seconds: float = 120.0
    coordinate_mode: str = "absolute-resized"

    def __post_init__(self) -> None:
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("model base_url must use HTTP or HTTPS")
        hostname = urlparse(self.base_url).hostname
        if hostname is None or not _is_local_model_host(hostname):
            raise ValueError("model base_url must resolve to a local or private host")
        if not self.model.strip():
            raise ValueError("model must not be empty")
        if self.timeout_seconds <= 0:
            raise ValueError("model timeout must be positive")
        if self.coordinate_mode not in {"absolute-resized", "relative-1000"}:
            raise ValueError("unsupported model coordinate mode")

    @classmethod
    def from_environment(cls) -> "ModelServiceConfig":
        values: dict[str, str] = {}
        config_path = Path(".devcontainer/model.env")
        if config_path.is_file():
            for line in config_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                values[key] = value
        return cls(
            base_url=values.get(
                "UI_TARS_BASE_URL",
                os.environ.get("UI_TARS_BASE_URL", "http://model:8000/v1"),
            ).rstrip("/"),
            model=values.get(
                "UI_TARS_MODEL", os.environ.get("UI_TARS_MODEL", "ui-tars")
            ),
            api_key=values.get(
                "UI_TARS_API_KEY", os.environ.get("UI_TARS_API_KEY", "local")
            ),
            timeout_seconds=float(
                values.get(
                    "UI_TARS_TIMEOUT_SECONDS",
                    os.environ.get("UI_TARS_TIMEOUT_SECONDS", "120"),
                )
            ),
            coordinate_mode=values.get("MODEL_COORDINATE_MODE", "absolute-resized"),
        )


def _is_local_model_host(hostname: str) -> bool:
    if hostname in {"localhost", "host.docker.internal", "model"}:
        return True
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return hostname.endswith(".local")
    return address.is_loopback or address.is_private or address.is_link_local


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
