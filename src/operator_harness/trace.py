"""Sanitized JSONL traces for replay and contract analysis."""

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import time
from typing import Mapping
from uuid import uuid4

from operator_harness.types import DeviceAction, Frame, ProgressEvent


@dataclass(frozen=True, slots=True)
class TraceHeader:
    trace_version: int
    trace_id: str
    task_sha256: str
    started_at: float


class TraceRecorder:
    def __init__(self, directory: Path, task: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.trace_id = uuid4().hex
        self.path = directory / f"{self.trace_id}.jsonl"
        self._file = self.path.open("x", encoding="utf-8")
        header = TraceHeader(
            trace_version=1,
            trace_id=self.trace_id,
            task_sha256=hashlib.sha256(task.encode()).hexdigest(),
            started_at=time.time(),
        )
        self._write({"kind": "header", **asdict(header)})

    def event(self, event: ProgressEvent, duration_ms: float | None = None) -> None:
        self._write(
            {
                "kind": "progress",
                "stage": event.stage.value,
                "status": event.status.value,
                "message": event.message,
                "duration_ms": duration_ms,
                "at": time.time(),
            }
        )

    def frame(self, frame: Frame, role: str) -> None:
        self._write(
            {
                "kind": "frame",
                "role": role,
                "sha256": hashlib.sha256(frame.data).hexdigest(),
                "width": frame.size.width,
                "height": frame.size.height,
                "media_type": frame.media_type,
                "at": time.time(),
            }
        )

    def action(self, action: DeviceAction) -> None:
        arguments = self._sanitize_arguments(action.arguments)
        self._write(
            {
                "kind": "action",
                "name": action.name.value,
                "arguments": arguments,
                "at": time.time(),
            }
        )

    def model_response(self, response: str) -> None:
        self._write(
            {
                "kind": "model-response",
                "sha256": hashlib.sha256(response.encode()).hexdigest(),
                "length": len(response),
                "at": time.time(),
            }
        )

    def close(self) -> None:
        if not self._file.closed:
            self._file.close()

    def _write(self, value: dict[str, object]) -> None:
        self._file.write(json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n")
        self._file.flush()

    @staticmethod
    def _sanitize_arguments(arguments: Mapping[str, object]) -> dict[str, object]:
        sanitized: dict[str, object] = {}
        for name, value in arguments.items():
            if name == "content" and isinstance(value, str):
                sanitized[name] = {
                    "redacted": True,
                    "length": len(value),
                    "sha256": hashlib.sha256(value.encode()).hexdigest(),
                }
            elif hasattr(value, "x") and hasattr(value, "y"):
                sanitized[name] = {"x": value.x, "y": value.y}
            else:
                sanitized[name] = value
        return sanitized
