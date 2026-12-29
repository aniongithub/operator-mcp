import json
import time

from operator_harness.provider import ProviderMetrics
from operator_harness.trace import TraceWriter


def test_trace_is_sanitized(tmp_path) -> None:
    task = "private task text"
    answer = "private answer"
    reason = "private visible evidence"

    path = TraceWriter(tmp_path).write(
        task=task,
        success=True,
        steps=2,
        started_at=time.perf_counter(),
        timeout_multiplier=2.0,
        answer=answer,
        verification_passed=True,
        verification_reason=reason,
        final_package="com.example.private",
        trajectory_path="private/trajectory/path",
        evidence=b"masked-pixels",
        decisions=(0, 1),
        metrics=(ProviderMetrics(total_ms=10, streamed=True),),
    )

    raw = path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert task not in raw
    assert answer not in raw
    assert reason not in raw
    assert "com.example.private" not in raw
    assert "private/trajectory/path" not in raw
    assert (tmp_path / payload["evidence_file"]).read_bytes() == b"masked-pixels"
    assert payload["success"] is True
    assert payload["timeout_multiplier"] == 2.0
    assert payload["decisions"] == [0, 1]
