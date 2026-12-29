"""Sanitized run summaries; no task text, screen content, model output, or secrets."""

import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from operator_harness.provider import ProviderMetrics


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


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
    provider_metrics: tuple[ProviderMetrics, ...]


class TraceWriter:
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
        metrics: tuple[ProviderMetrics, ...],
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
            json.dumps(asdict(summary), separators=(",", ":"), sort_keys=True),
            encoding="utf-8",
        )
        return path
