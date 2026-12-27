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
        return Frame(
            data=b"frame",
            size=Size(100, 200),
            media_type="image/jpeg",
            sequence=self.frames,
            captured_at=1.0,
            motion_class="stable",
        )

    def post_action_frame(self, before: Frame, action_started_at: float):
        return self.next_frame(), None, 1.0

    def click(self, point) -> None:
        self.clicks.append(point)


class FakeModel:
    def __init__(self, config) -> None:
        self.config = config
        self.closed = False
        self.last_metrics = None

    @staticmethod
    def phone_view(frame: Frame) -> Frame:
        return frame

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

    def would_regress_progress(self, task, frame, proposed_action, history) -> bool:
        return proposed_action == "press_home"


def test_open_app_uses_visible_keyboard_focus() -> None:
    class FocusDevice:
        def __init__(self) -> None:
            self.keys = []
            self.home = False

        def press_home(self) -> None:
            self.home = True

        def _tap_key(self, code: int) -> None:
            self.keys.append(code)

        def next_frame(self) -> Frame:
            return Frame(data=b"frame", size=Size(1, 1), media_type="image/jpeg")

    class FocusModel:
        def __init__(self) -> None:
            self.labels = iter(("Gmail", "YouTube"))

        def identify_focused_control(self, frame: Frame) -> str:
            return next(self.labels)

    device = FocusDevice()
    ExperimentalAgentRunner._open_app_by_focus(device, FocusModel(), "YouTube")

    assert device.home is True
    assert device.keys == [0x2B, 0x2B, 0x28]


def test_recovery_instruction_changes_ineffective_action_kind() -> None:
    click_recovery = ExperimentalAgentRunner._recovery_instruction(
        "task", MobileActionName.CLICK
    )
    home_recovery = ExperimentalAgentRunner._recovery_instruction(
        "task", MobileActionName.PRESS_HOME
    )

    assert "press_back" in click_recovery
    assert "MUST output click" in home_recovery


def test_runner_rejects_home_that_discards_progress(tmp_path: Path) -> None:
    class ProgressDevice(FakeDevice):
        def __init__(self, config) -> None:
            super().__init__(config)
            self.state = b"before"

        def next_frame(self) -> Frame:
            self.frames += 1
            return Frame(
                self.state,
                Size(100, 200),
                "image/jpeg",
                sequence=self.frames,
                captured_at=1.0,
                motion_class="stable",
            )

        def post_action_frame(self, before: Frame, action_started_at: float):
            self.state = b"after"
            return self.next_frame(), 1.0, 2.0

    class RegressiveModel(FakeModel):
        def __init__(self, config) -> None:
            super().__init__(config)
            self.calls = 0

        def infer(self, task, frame, history) -> str:
            self.calls += 1
            if self.calls == 1:
                return "Thought: progress\nAction: click(point='<point>500 500</point>')"
            return "Thought: regress\nAction: press_home()"

        def verify(self, task, frame) -> Verification:
            return Verification(False, "Task is not complete.")

    runner = ExperimentalAgentRunner(
        NanoKvmConnectionConfig(settle_seconds=0),
        ModelServiceConfig(),
        max_steps=2,
        trace_directory=tmp_path,
        device_factory=ProgressDevice,
        model_factory=RegressiveModel,
    )

    events = tuple(runner.run("open app and search"))
    runner.close()

    assert any(
        event.stage is ProgressStage.VALIDATE
        and event.status is ProgressStatus.FAILED
        and "rejected press_home" in event.message
        for event in events
    )
    assert events[-1].status is ProgressStatus.FAILED


def test_runner_visibly_establishes_home_before_task(tmp_path: Path) -> None:
    class HomeDevice(FakeDevice):
        def __init__(self, config) -> None:
            super().__init__(config)
            self.home_calls = 0

        def press_home(self) -> None:
            self.home_calls += 1

        def post_action_frame(self, before: Frame, action_started_at: float):
            return self.next_frame(), 1.0, 2.0

    class HomeModel(FakeModel):
        def is_home_screen(self, frame: Frame) -> bool:
            return True

    devices = []
    runner = ExperimentalAgentRunner(
        NanoKvmConnectionConfig(settle_seconds=0),
        ModelServiceConfig(),
        max_steps=1,
        trace_directory=tmp_path,
        device_factory=lambda config: (
            devices.append(HomeDevice(config)) or devices[-1]
        ),
        model_factory=HomeModel,
        ensure_home_before_task=True,
    )

    events = tuple(runner.run("task"))
    runner.close()

    assert devices[0].home_calls == 1
    assert any("Home precondition verified" in event.message for event in events)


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
