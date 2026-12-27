"""Immutable values shared by the experimental harness contracts."""

from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Mapping


class UiTarsProfile(StrEnum):
    MOBILE_USE = "MOBILE_USE"


class MobileActionName(StrEnum):
    CLICK = "click"
    LONG_PRESS = "long_press"
    TYPE = "type"
    SCROLL = "scroll"
    OPEN_APP = "open_app"
    DRAG = "drag"
    PRESS_HOME = "press_home"
    PRESS_BACK = "press_back"
    FINISHED = "finished"


class ProgressStage(StrEnum):
    RECEIVED = "received"
    CONNECTION = "connection"
    OBSERVE = "observe"
    INFER = "infer"
    VALIDATE = "validate"
    ACT = "act"
    SETTLE = "settle"
    REOBSERVE = "re-observe"
    VERIFY = "verify"
    TERMINAL = "terminal"


class ProgressStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    stage: ProgressStage
    status: ProgressStatus
    message: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "stage", ProgressStage(self.stage))
        object.__setattr__(self, "status", ProgressStatus(self.status))
        if not self.message.strip():
            raise ValueError("progress event message must not be empty")

    def render(self) -> str:
        return f"[{self.stage.value}:{self.status.value}] {self.message}"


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
class Viewport:
    left: int
    top: int
    size: Size
    source_size: Size

    def __post_init__(self) -> None:
        if self.left < 0 or self.top < 0:
            raise ValueError("viewport origin must not be negative")
        if self.left + self.size.width > self.source_size.width:
            raise ValueError("viewport exceeds source width")
        if self.top + self.size.height > self.source_size.height:
            raise ValueError("viewport exceeds source height")

    def map_to_source(self, point: Point) -> Point:
        pixel_x = self.left + point.x * max(self.size.width - 1, 1)
        pixel_y = self.top + point.y * max(self.size.height - 1, 1)
        return Point(
            pixel_x / max(self.source_size.width - 1, 1),
            pixel_y / max(self.source_size.height - 1, 1),
        )


PHONE_VIEWPORT = Viewport(
    left=717,
    top=0,
    size=Size(width=486, height=1080),
    source_size=Size(width=1920, height=1080),
)


@dataclass(frozen=True, slots=True)
class Frame:
    data: bytes
    size: Size
    media_type: str = "image/png"
    viewport: Viewport | None = None
    sequence: int | None = None
    captured_at: float | None = None
    content_hash: str | None = None
    motion_score: float | None = None
    motion_class: str | None = None
    dropped_frames: int = 0

    def __post_init__(self) -> None:
        if not self.data:
            raise ValueError("frame data must not be empty")
        if not self.media_type:
            raise ValueError("media_type must not be empty")


@dataclass(frozen=True, slots=True)
class ModelRequest:
    instruction: str
    frame: Frame
    profile: UiTarsProfile = UiTarsProfile.MOBILE_USE

    def __post_init__(self) -> None:
        if not self.instruction.strip():
            raise ValueError("instruction must not be empty")
        object.__setattr__(self, "profile", UiTarsProfile(self.profile))


@dataclass(frozen=True, slots=True)
class ModelResponse:
    text: str


@dataclass(frozen=True, slots=True)
class DeviceAction:
    name: MobileActionName
    arguments: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", MobileActionName(self.name))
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
    ui_tars_profile: UiTarsProfile = UiTarsProfile.MOBILE_USE

    def __post_init__(self) -> None:
        if self.max_steps <= 0:
            raise ValueError("max_steps must be positive")
        if self.verification_attempts <= 0:
            raise ValueError("verification_attempts must be positive")
        object.__setattr__(
            self,
            "ui_tars_profile",
            UiTarsProfile(self.ui_tars_profile),
        )
