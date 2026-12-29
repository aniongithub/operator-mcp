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
    reasoning_effort: str | None = None
    temperature: float = 1.0
    top_p: float = 0.95
    top_k: int = 64
    max_completion_tokens: int = 2048
    timeout_multiplier: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "base_url", _base_url(self.base_url))
        model = self.model.strip() if self.model else None
        object.__setattr__(self, "model", model)
        if self.timeout_seconds <= 0:
            raise ConfigurationError("provider timeout must be positive")
        if self.reasoning_effort not in {None, "low", "medium", "high", "xhigh"}:
            raise ConfigurationError("reasoning effort is invalid")
        if not 0 <= self.temperature <= 2 or not 0 < self.top_p <= 1:
            raise ConfigurationError("provider sampling values are invalid")
        if self.top_k <= 0 or self.max_completion_tokens <= 0:
            raise ConfigurationError("provider token limits must be positive")
        if self.timeout_multiplier <= 0:
            raise ConfigurationError("timeout multiplier must be positive")

    @property
    def effective_timeout_seconds(self) -> float:
        return self.timeout_seconds * self.timeout_multiplier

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
            reasoning_effort=os.environ.get("OPERATOR_REASONING_EFFORT") or None,
            temperature=float(os.environ.get("OPERATOR_TEMPERATURE", "1.0")),
            top_p=float(os.environ.get("OPERATOR_TOP_P", "0.95")),
            top_k=int(os.environ.get("OPERATOR_TOP_K", "64")),
            max_completion_tokens=int(
                os.environ.get("OPERATOR_MAX_COMPLETION_TOKENS", "2048")
            ),
            timeout_multiplier=float(
                os.environ.get("OPERATOR_TIMEOUT_MULTIPLIER", "1")
            ),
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
    approval_policy: str = "allow_all"
    trace_mode: str = "full"
    max_steps: int = 20
    trace_directory: Path = Path(".operator-traces")

    def __post_init__(self) -> None:
        if self.approval_policy != "allow_all":
            raise ConfigurationError("only the experimental allow_all policy is currently built in")
        if self.trace_mode not in {"full", "sanitized"}:
            raise ConfigurationError("OPERATOR_TRACE_MODE must be full or sanitized")
        if self.max_steps <= 0:
            raise ConfigurationError("OPERATOR_MAX_STEPS must be positive")
        object.__setattr__(self, "trace_directory", Path(self.trace_directory))

    @classmethod
    def from_environment(cls) -> "HarnessConfig":
        return cls(
            provider=ProviderConfig.from_environment(),
            device=DeviceConfig.from_environment(),
            approval_policy=os.environ.get("OPERATOR_APPROVAL_POLICY", "allow_all"),
            trace_mode=os.environ.get("OPERATOR_TRACE_MODE", "full"),
            max_steps=int(os.environ.get("OPERATOR_MAX_STEPS", "20")),
            trace_directory=Path(
                os.environ.get("OPERATOR_TRACE_DIRECTORY", ".operator-traces")
            ),
        )
