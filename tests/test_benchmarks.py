import json
from pathlib import Path


def test_approved_readonly_library_has_twenty_sanitized_tasks() -> None:
    path = Path(__file__).parents[1] / "benchmarks/mobile_tasks.json"
    suite = json.loads(path.read_text(encoding="utf-8"))

    assert suite["suite"] == "portal-openai-compatible-v1"
    assert len(suite["tasks"]) == 20
    assert all(task["independent_visible_oracle"] for task in suite["tasks"])
    assert all(task["cleanup"] for task in suite["tasks"])
    assert suite["default_evidence_policy"]["external_upload"] is False
