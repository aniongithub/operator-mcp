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
        answer=answer,
        verification_passed=True,
        verification_reason=reason,
        final_package="com.example.private",
        decisions=(0, 1),
        metrics=(ProviderMetrics(total_ms=10, streamed=True),),
    )

    raw = path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert task not in raw
    assert answer not in raw
    assert reason not in raw
    assert "com.example.private" not in raw
    assert payload["success"] is True
    assert payload["decisions"] == [0, 1]
