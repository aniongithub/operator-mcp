from io import BytesIO
import json
from pathlib import Path

from PIL import Image

from operator_harness import (
    DeviceAction,
    Frame,
    MobileActionName,
    Size,
    TraceRecorder,
)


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


def test_trace_saves_only_selected_before_and_latest_after_frames(
    tmp_path: Path,
) -> None:
    image = Image.new("RGB", (2, 2), "black")
    data = BytesIO()
    image.save(data, format="JPEG")
    frame = Frame(data=data.getvalue(), size=Size(2, 2), media_type="image/jpeg")
    trace = TraceRecorder(tmp_path, "task")

    trace.frame(frame, "observe")
    trace.frame(frame, "observe")
    trace.frame(frame, "re-observe")
    trace.close()

    evidence = tmp_path / "evidence" / trace.trace_id
    assert sorted(path.name for path in evidence.iterdir()) == ["after.jpg", "before.jpg"]
