import os
from pathlib import Path

import operator_harness

ROOT = Path(__file__).parents[1]


def test_external_mobilerun_telemetry_is_disabled() -> None:
    assert operator_harness is not None
    assert os.environ["DO_NOT_TRACK"] == "1"


def test_legacy_backends_and_bundled_model_services_are_absent() -> None:
    removed = (
        "src/operator_harness/nanokvm.py",
        "src/operator_harness/cursor_detection.py",
        "src/operator_harness/action_parser.py",
        "src/operator_harness/model.py",
        ".devcontainer/model-download.py",
        ".devcontainer/model-serve.py",
        ".devcontainer/model.env",
        ".devcontainer/model-configs",
        ".devcontainer/model",
        "tests/test_nanokvm.py",
        "tests/test_cursor_detection.py",
        "tests/fixtures",
        "benchmarks/model_matrix.json",
        "benchmarks/smoke_subset.json",
    )
    assert all(not (ROOT / path).exists() for path in removed)


def test_runtime_source_has_no_legacy_provider_or_transport_references() -> None:
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "src/operator_harness").glob("*.py")
    ).casefold()
    for forbidden in (
        "nanokvm",
        "ui-tars",
        "vllm",
        "mjpeg",
        "websocket hid",
        "pointer calibration",
        "mobile_use",
    ):
        assert forbidden not in source


def test_compose_contains_only_the_app_service() -> None:
    compose = (ROOT / ".devcontainer/docker-compose.yml").read_text(encoding="utf-8")
    assert "  app:" in compose
    assert "  model:" not in compose
    assert "model-download" not in compose
    assert "nvcr.io" not in compose


def test_compose_uses_narrow_hotplug_safe_usb_passthrough() -> None:
    compose = (ROOT / ".devcontainer/docker-compose.yml").read_text(encoding="utf-8")
    assert "source: /dev/bus/usb" in compose
    assert "target: /dev/bus/usb" in compose
    assert '"c 189:* rmw"' in compose
    assert '      - "46"' in compose
    assert "privileged:" not in compose
