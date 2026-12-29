"""Local task traces for experiments and future sanitized production runs."""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import time
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from typing import Any, cast
from uuid import uuid4


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _json_value(value: object) -> object:
    if is_dataclass(value):
        return asdict(cast(Any, value))
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return model_dump(mode="json")
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, bytes):
        return {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
    raise TypeError(f"unsupported trace value: {type(value).__name__}")


@dataclass(frozen=True, slots=True)
class RunSummary:
    trace_id: str
    task_sha256: str
    success: bool
    steps: int | None
    duration_ms: float
    timeout_multiplier: float
    answer_sha256: str | None
    verification_passed: bool
    verification_reason_sha256: str | None
    final_package_sha256: str
    trajectory_sha256: str | None
    evidence_file: str | None
    decisions: tuple[int | None, ...]
    provider_metrics: tuple[object, ...]


class TraceSession:
    """Append-only full or sanitized trace for one task."""

    def __init__(self, directory: Path, mode: str, task: str) -> None:
        self.trace_id = uuid4().hex
        self.mode = mode
        self.root = directory / self.trace_id
        self.root.mkdir(parents=True, exist_ok=False)
        self.events_path = self.root / "events.jsonl"
        self.started_at = time.perf_counter()
        self._sequence = 0
        self.record(
            "task.start",
            task=(task if mode == "full" else None),
            task_sha256=_digest(task),
            trace_mode=mode,
        )

    def record(self, kind: str, **data: object) -> None:
        self._sequence += 1
        row = {
            "sequence": self._sequence,
            "at": time.time(),
            "kind": kind,
            **data,
        }
        with self.events_path.open("a", encoding="utf-8") as file:
            file.write(
                json.dumps(
                    row,
                    default=_json_value,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                + "\n"
            )

    def write_evidence(self, name: str, data: bytes | None) -> str | None:
        if data is None:
            return None
        evidence = self.root / "evidence"
        evidence.mkdir(exist_ok=True)
        path = evidence / name
        path.write_bytes(data)
        return str(path.relative_to(self.root))

    def record_provider_request(
        self,
        call_id: str,
        purpose: str,
        endpoint: str,
        payload: dict[str, Any],
    ) -> None:
        evidence_files: list[str] = []
        if self.mode == "full":
            for message_index, message in enumerate(payload.get("messages") or ()):
                for part_index, part in enumerate(message.get("content") or ()):
                    if not isinstance(part, dict) or part.get("type") != "image_url":
                        continue
                    url = (part.get("image_url") or {}).get("url")
                    if not isinstance(url, str) or ";base64," not in url:
                        continue
                    try:
                        image = base64.b64decode(url.split(";base64,", 1)[1])
                    except ValueError:
                        continue
                    path = self.write_evidence(
                        f"{call_id}-message-{message_index}-part-{part_index}.png",
                        image,
                    )
                    if path is not None:
                        evidence_files.append(path)
        self.record(
            "provider.request",
            call_id=call_id,
            purpose=purpose,
            endpoint=endpoint,
            method="POST",
            payload=(payload if self.mode == "full" else None),
            evidence_files=evidence_files,
        )

    def copy_trajectory(self, trajectory_path: str | None) -> str | None:
        if not trajectory_path:
            return None
        source = Path(trajectory_path)
        if not source.exists():
            return None
        target = self.root / "trajectory"
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            target.mkdir()
            shutil.copy2(source, target / source.name)
        return str(target.relative_to(self.root))

    def finish(self, **data: object) -> Path:
        self.record(
            "task.finish",
            duration_ms=(time.perf_counter() - self.started_at) * 1000,
            **data,
        )
        return self.events_path


class TraceWriter:
    """Legacy compact summary writer retained for sanitized mode."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def write(
        self,
        *,
        task: str,
        success: bool,
        steps: int | None,
        started_at: float,
        timeout_multiplier: float,
        answer: str | None,
        verification_passed: bool,
        verification_reason: str,
        final_package: str,
        trajectory_path: str | None,
        evidence: bytes | None,
        decisions: tuple[int | None, ...],
        metrics: tuple[object, ...],
    ) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        trace_id = uuid4().hex
        evidence_file = None
        if evidence is not None:
            evidence_file = f"{trace_id}.png"
            (self.directory / evidence_file).write_bytes(evidence)
        summary = RunSummary(
            trace_id=trace_id,
            task_sha256=_digest(task),
            success=success,
            steps=steps,
            duration_ms=(time.perf_counter() - started_at) * 1000,
            timeout_multiplier=timeout_multiplier,
            answer_sha256=_digest(answer) if answer else None,
            verification_passed=verification_passed,
            verification_reason_sha256=(
                _digest(verification_reason) if verification_reason else None
            ),
            final_package_sha256=_digest(final_package),
            trajectory_sha256=_digest(trajectory_path) if trajectory_path else None,
            evidence_file=evidence_file,
            decisions=decisions,
            provider_metrics=metrics,
        )
        path = self.directory / f"{trace_id}.json"
        path.write_text(
            json.dumps(
                asdict(summary),
                default=_json_value,
                separators=(",", ":"),
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        return path
