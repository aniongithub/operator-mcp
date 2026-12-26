import json
from pathlib import Path

from operator_harness import DeviceAction, MobileActionName, TraceRecorder


def test_trace_redacts_typed_content_and_never_stores_task(tmp_path: Path) -> None:
    task = "open youtube and search for private-query"
    trace = TraceRecorder(tmp_path, task)
    trace.action(DeviceAction(MobileActionName.TYPE, {"content": "private-query"}))
    trace.close()

    content = trace.path.read_text(encoding="utf-8")
    records = [json.loads(line) for line in content.splitlines()]

    assert task not in content
    assert "private-query" not in content
    assert records[1]["arguments"]["content"]["redacted"] is True
