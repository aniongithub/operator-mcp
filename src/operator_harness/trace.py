"""Sanitized JSONL traces for replay and contract analysis."""

from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
import time
from typing import Mapping
from uuid import uuid4

from io import BytesIO

from PIL import Image

from operator_harness.types import DeviceAction, Frame, PHONE_VIEWPORT, ProgressEvent


@dataclass(frozen=True, slots=True)
class TraceHeader:
    trace_version: int
    trace_id: str
    task_sha256: str
    started_at: float
    environment_revision: str


class TraceRecorder:
    def __init__(self, directory: Path, task: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.trace_id = uuid4().hex
        self.path = directory / f"{self.trace_id}.jsonl"
        self._evidence_directory = directory / "evidence" / self.trace_id
        self._before_saved = False
        self._file = self.path.open("x", encoding="utf-8")
        header = TraceHeader(
            trace_version=1,
            trace_id=self.trace_id,
            task_sha256=hashlib.sha256(task.encode()).hexdigest(),
            started_at=time.time(),
            environment_revision="minimum-brightness-v1",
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
        evidence_path = None
        if role == "observe" and not self._before_saved:
            evidence_path = self._save_evidence(frame, "before.jpg")
            self._before_saved = True
        elif role == "re-observe":
            evidence_path = self._save_evidence(frame, "after.jpg")
        self._write(
            {
                "kind": "frame",
                "role": role,
                "sha256": hashlib.sha256(frame.data).hexdigest(),
                "width": frame.size.width,
                "height": frame.size.height,
                "media_type": frame.media_type,
                "evidence": evidence_path,
                "sequence": frame.sequence,
                "captured_at": frame.captured_at,
                "age_ms": (
                    (time.time() - frame.captured_at) * 1000
                    if frame.captured_at is not None
                    else None
                ),
                "content_hash": frame.content_hash,
                "motion_score": frame.motion_score,
                "motion_class": frame.motion_class,
                "dropped_frames": frame.dropped_frames,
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

    def model_response(self, response: str, metrics=None) -> None:
        metric_values = None
        if metrics is not None:
            metric_values = {
                "ttft_ms": metrics.ttft_ms,
                "queue_ms": metrics.queue_ms,
                "prefill_ms": metrics.prefill_ms,
                "decode_ms": metrics.decode_ms,
                "total_ms": metrics.total_ms,
                "prompt_tokens": metrics.prompt_tokens,
                "output_tokens": metrics.output_tokens,
                "tokens_per_second": metrics.tokens_per_second,
                "server_e2e_ms": metrics.server_e2e_ms,
            }
        self._write(
            {
                "kind": "model-response",
                "sha256": hashlib.sha256(response.encode()).hexdigest(),
                "length": len(response),
                "metrics": metric_values,
                "at": time.time(),
            }
        )

    def close(self) -> None:
        if not self._file.closed:
            self._file.close()

    def _save_evidence(self, frame: Frame, name: str) -> str:
        self._evidence_directory.mkdir(parents=True, exist_ok=True)
        path = self._evidence_directory / name
        if frame.size == PHONE_VIEWPORT.source_size:
            with Image.open(BytesIO(frame.data)) as image:
                cropped = image.crop(
                    (
                        PHONE_VIEWPORT.left,
                        PHONE_VIEWPORT.top,
                        PHONE_VIEWPORT.left + PHONE_VIEWPORT.size.width,
                        PHONE_VIEWPORT.top + PHONE_VIEWPORT.size.height,
                    )
                )
                cropped.save(path, format="JPEG", quality=90)
        else:
            path.write_bytes(frame.data)
        return str(path)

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
