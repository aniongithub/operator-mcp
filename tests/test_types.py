from dataclasses import FrozenInstanceError

import pytest

from operator_harness import (
    DeviceAction,
    Frame,
    HarnessConfig,
    MobileActionName,
    ModelRequest,
    RunResult,
    Size,
    UiTarsProfile,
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


def test_config_is_immutable_and_targets_mobile_use() -> None:
    config = HarnessConfig()

    assert config.ui_tars_profile is UiTarsProfile.MOBILE_USE
    with pytest.raises(FrozenInstanceError):
        config.max_steps = 99


def test_model_requests_explicitly_target_mobile_use() -> None:
    frame = Frame(data=b"frame", size=Size(width=1, height=1))

    request = ModelRequest(instruction="inspect", frame=frame)

    assert request.profile is UiTarsProfile.MOBILE_USE


def test_mobile_use_action_vocabulary_matches_ui_tars() -> None:
    assert tuple(action.value for action in MobileActionName) == (
        "click",
        "long_press",
        "type",
        "scroll",
        "open_app",
        "drag",
        "press_home",
        "press_back",
        "finished",
    )


def test_frame_and_request_reject_empty_required_values() -> None:
    with pytest.raises(ValueError):
        Frame(data=b"", size=Size(width=1, height=1))

    frame = Frame(data=b"frame", size=Size(width=1, height=1))
    with pytest.raises(ValueError):
        ModelRequest(instruction="  ", frame=frame)


def test_action_copies_and_freezes_arguments() -> None:
    arguments = {"point": (1, 2)}
    action = DeviceAction(name=MobileActionName.CLICK, arguments=arguments)
    arguments["point"] = (3, 4)

    assert action.arguments["point"] == (1, 2)
    with pytest.raises(TypeError):
        action.arguments["point"] = (5, 6)


def test_action_rejects_names_outside_mobile_use() -> None:
    with pytest.raises(ValueError):
        DeviceAction(name="tap")


def test_run_result_rejects_negative_step_count() -> None:
    with pytest.raises(ValueError):
        RunResult(completed=False, steps=-1)
