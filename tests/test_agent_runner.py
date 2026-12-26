from pathlib import Path

from operator_harness import (
    ExperimentalAgentRunner,
    MobileActionName,
    Frame,
    ModelServiceConfig,
    NanoKvmConnectionConfig,
    ProgressStage,
    ProgressStatus,
    Size,
    Verification,
)


class FakeDevice:
    def __init__(self, config) -> None:
        self.connected = False
        self.closed = False
        self.clicks = []
        self.frames = 0

    def connect(self) -> None:
        self.connected = True

    def close(self) -> None:
        self.closed = True

    def next_frame(self) -> Frame:
        self.frames += 1
        return Frame(data=f"frame-{self.frames}".encode(), size=Size(100, 200), media_type="image/jpeg")

    def click(self, point) -> None:
        self.clicks.append(point)


class FakeModel:
    def __init__(self, config) -> None:
        self.closed = False

    def healthcheck(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    def infer(self, task, frame, history) -> str:
        if history:
            return "Thought: the final result is visible\nAction: finished(content='done')"
        return "Thought: tap the visible target\nAction: click(point='<point>500 500</point>')"

    def verify(self, task, frame) -> Verification:
        return Verification(passed=True, reason="target is visible")


def test_recovery_instruction_changes_ineffective_action_kind() -> None:
    click_recovery = ExperimentalAgentRunner._recovery_instruction(
        "task", MobileActionName.CLICK
    )
    home_recovery = ExperimentalAgentRunner._recovery_instruction(
        "task", MobileActionName.PRESS_HOME
    )

    assert "press_back" in click_recovery
    assert "MUST output click" in home_recovery


def test_agent_runner_streams_measured_loop_and_verifies(tmp_path: Path) -> None:
    devices = []
    models = []

    def device_factory(config):
        device = FakeDevice(config)
        devices.append(device)
        return device

    def model_factory(config):
        model = FakeModel(config)
        models.append(model)
        return model

    runner = ExperimentalAgentRunner(
        NanoKvmConnectionConfig(settle_seconds=0),
        ModelServiceConfig(),
        max_steps=2,
        trace_directory=tmp_path,
        device_factory=device_factory,
        model_factory=model_factory,
    )

    events = tuple(runner.run("open youtube and search for <foo>"))
    runner.close()

    stages = [event.stage for event in events]
    for stage in (
        ProgressStage.OBSERVE,
        ProgressStage.INFER,
        ProgressStage.VALIDATE,
        ProgressStage.ACT,
        ProgressStage.SETTLE,
        ProgressStage.REOBSERVE,
        ProgressStage.VERIFY,
    ):
        assert stage in stages
    assert events[-1].stage is ProgressStage.TERMINAL
    assert events[-1].status is ProgressStatus.SUCCEEDED
    assert devices[0].clicks
    assert devices[0].closed
    assert models[0].closed
    assert len(tuple(tmp_path.glob("*.jsonl"))) == 1
