from pathlib import Path
from types import SimpleNamespace

import pytest

from operator_harness import DeviceConfig, HarnessConfig, HarnessRunner, ProviderConfig
from operator_harness.provider import VisibleVerification


@pytest.mark.asyncio
async def test_runner_requires_agent_and_independent_visible_verification(
    monkeypatch, tmp_path: Path
) -> None:
    runner = HarnessRunner(
        HarnessConfig(
            provider=ProviderConfig(
                base_url="https://provider.example/v1",
                model="model",
            ),
            device=DeviceConfig(serial="test-device"),
            trace_mode="sanitized",
            trace_directory=tmp_path,
        )
    )
    await runner.provider.aclose()

    class Provider:
        metrics_history = []
        decision_history = [0]

        def set_trace(self, trace):
            pass

        async def verify_visible(self, task, state, screenshot):
            return VisibleVerification(False, "not visibly complete")

    class Session:
        device = object()
        oracle = SimpleNamespace(
            state=lambda: SimpleNamespace(resumed_package="com.example")
        )

        async def reset_home(self):
            return None

    class Operator:
        async def do(self, device, task, max_steps, timeout):
            return SimpleNamespace(
                success=True,
                answer="claimed done",
                steps=2,
                trajectory_path="private/run/path",
            )

    class Snapshot:
        ui = SimpleNamespace(formatted_text="visible state")
        screenshot = b"pixels"

    class Screen:
        def __init__(self, device, mask):
            pass

        async def observe(self, screenshot):
            return Snapshot()

    monkeypatch.setattr("operator_harness.runner.ScreenProvider", Screen)
    runner.provider = Provider()
    runner._session = Session()
    runner._operator = Operator()

    result = await runner.run("task")

    assert result.success is False
    assert result.verification_reason == "not visibly complete"
    assert result.trace_path.exists()
