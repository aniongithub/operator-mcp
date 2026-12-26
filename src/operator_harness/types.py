"""Immutable values shared by the experimental harness contracts."""

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True, slots=True)
class Size:
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("width and height must be positive")


@dataclass(frozen=True, slots=True)
class Point:
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Frame:
    data: bytes
    size: Size
    media_type: str = "image/png"

    def __post_init__(self) -> None:
        if not self.data:
            raise ValueError("frame data must not be empty")
        if not self.media_type:
            raise ValueError("media_type must not be empty")


@dataclass(frozen=True, slots=True)
class ModelRequest:
    instruction: str
    frame: Frame

    def __post_init__(self) -> None:
        if not self.instruction.strip():
            raise ValueError("instruction must not be empty")


@dataclass(frozen=True, slots=True)
class ModelResponse:
    text: str


@dataclass(frozen=True, slots=True)
class DeviceAction:
    name: str
    arguments: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("action name must not be empty")
        object.__setattr__(self, "arguments", MappingProxyType(dict(self.arguments)))


@dataclass(frozen=True, slots=True)
class VerificationResult:
    passed: bool
    reason: str = ""


@dataclass(frozen=True, slots=True)
class RunResult:
    completed: bool
    steps: int
    message: str = ""

    def __post_init__(self) -> None:
        if self.steps < 0:
            raise ValueError("steps must not be negative")


@dataclass(frozen=True, slots=True)
class HarnessConfig:
    max_steps: int = 12
    verification_attempts: int = 1

    def __post_init__(self) -> None:
        if self.max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if self.verification_attempts <= 0:
            raise ValueError("verification_attempts must be positive")
