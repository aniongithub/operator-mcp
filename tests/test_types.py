from dataclasses import FrozenInstanceError

import pytest

from operator_harness import (
    DeviceAction,
    Frame,
    HarnessConfig,
    ModelRequest,
    RunResult,
    Size,
)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_steps", 0),
        ("verification_attempts", 0),
    ],
)
def test_config_requires_positive_limits(field: str, value: int) -> None:
    with pytest.raises(ValueError):
        HarnessConfig(**{field: value})


def test_config_is_immutable() -> None:
    config = HarnessConfig()

    with pytest.raises(FrozenInstanceError):
        config.max_steps = 99


def test_frame_and_request_reject_empty_required_values() -> None:
    with pytest.raises(ValueError):
        Frame(data=b"", size=Size(width=1, height=1))

    frame = Frame(data=b"frame", size=Size(width=1, height=1))
    with pytest.raises(ValueError):
        ModelRequest(instruction="  ", frame=frame)


def test_action_copies_and_freezes_arguments() -> None:
    arguments = {"x": 1}
    action = DeviceAction(name="tap", arguments=arguments)
    arguments["x"] = 2

    assert action.arguments["x"] == 1
    with pytest.raises(TypeError):
        action.arguments["x"] = 3


def test_run_result_rejects_negative_step_count() -> None:
    with pytest.raises(ValueError):
        RunResult(completed=False, steps=-1)
