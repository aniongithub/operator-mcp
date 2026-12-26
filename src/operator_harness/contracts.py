"""Composable seams for operator experiments."""

from collections.abc import Iterable
from typing import Protocol, runtime_checkable

from operator_harness.types import (
    DeviceAction,
    Frame,
    ModelRequest,
    ModelResponse,
    Point,
    ProgressEvent,
    RunResult,
    Size,
    VerificationResult,
)


@runtime_checkable
class FrameSource(Protocol):
    def next_frame(self) -> Frame:
        """Return the next frame available to an experiment."""


@runtime_checkable
class ModelClient(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse:
        """Produce one UI-TARS MOBILE_USE response for an explicit request."""


@runtime_checkable
class Device(Protocol):
    def perform(self, action: DeviceAction) -> None:
        """Perform one explicit action on the target device."""


@runtime_checkable
class Geometry(Protocol):
    def map_point(self, point: Point, source: Size, target: Size) -> Point:
        """Map a point between source and target coordinate spaces."""


@runtime_checkable
class Verifier(Protocol):
    def verify(self, task: str, before: Frame, after: Frame) -> VerificationResult:
        """Evaluate whether one attempted step advanced the task."""


@runtime_checkable
class AgentLoop(Protocol):
    def run(self, task: str) -> RunResult:
        """Run an experiment-specific orchestration policy."""


@runtime_checkable
class CommandRunner(Protocol):
    def run(self, command: str) -> Iterable[ProgressEvent]:
        """Execute one command while yielding ordered progress events."""
