"""Environment-backed configuration for the Portal harness."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping
from urllib.parse import urlparse


class ConfigurationError(ValueError):
    pass


def _base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ConfigurationError("OPERATOR_OPENAI_BASE_URL must be an HTTP(S) URL")
    return value if parsed.path.rstrip("/").endswith("/v1") else f"{value}/v1"


def _headers(value: str) -> Mapping[str, str]:
    try:
        parsed = json.loads(value or "{}")
    except json.JSONDecodeError as error:
        raise ConfigurationError("OPERATOR_OPENAI_HEADERS must be valid JSON") from error
    if not isinstance(parsed, dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in parsed.items()
    ):
        raise ConfigurationError("OPERATOR_OPENAI_HEADERS must be a JSON string map")
    return parsed


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    base_url: str
    model: str | None = None
    api_key: str | None = field(default=None, repr=False)
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    timeout_seconds: float = 120.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_url", _base_url(self.base_url))
        model = self.model.strip() if self.model else None
        object.__setattr__(self, "model", model)
        if self.timeout_seconds <= 0:
            raise ConfigurationError("provider timeout must be positive")

    @classmethod
    def from_environment(cls) -> "ProviderConfig":
        base_url = os.environ.get("OPERATOR_OPENAI_BASE_URL")
        if not base_url:
            raise ConfigurationError("OPERATOR_OPENAI_BASE_URL is required")
        return cls(
            base_url=base_url,
            model=os.environ.get("OPERATOR_OPENAI_MODEL") or None,
            api_key=os.environ.get("OPERATOR_OPENAI_API_KEY") or None,
            headers=_headers(os.environ.get("OPERATOR_OPENAI_HEADERS", "{}")),
            timeout_seconds=float(os.environ.get("OPERATOR_MODEL_TIMEOUT_SECONDS", "120")),
        )


@dataclass(frozen=True, slots=True)
class DeviceConfig:
    serial: str | None = None
    portal_mode: str = "required"

    @classmethod
    def from_environment(cls) -> "DeviceConfig":
        return cls(serial=os.environ.get("OPERATOR_ADB_SERIAL") or None)


@dataclass(frozen=True, slots=True)
class HarnessConfig:
    provider: ProviderConfig
    device: DeviceConfig = DeviceConfig()
    max_steps: int = 20
    trace_directory: Path = Path(".operator-traces")

    def __post_init__(self) -> None:
        if self.max_steps <= 0:
            raise ConfigurationError("OPERATOR_MAX_STEPS must be positive")
        object.__setattr__(self, "trace_directory", Path(self.trace_directory))

    @classmethod
    def from_environment(cls) -> "HarnessConfig":
        return cls(
            provider=ProviderConfig.from_environment(),
            device=DeviceConfig.from_environment(),
            max_steps=int(os.environ.get("OPERATOR_MAX_STEPS", "20")),
            trace_directory=Path(
                os.environ.get("OPERATOR_TRACE_DIRECTORY", ".operator-traces")
            ),
        )
