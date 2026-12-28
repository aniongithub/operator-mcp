import pytest

from operator_harness import DeviceConfig, DeviceConnectionError, PortalDeviceSession
from operator_harness.device import AdbStateOracle, AndroidState, discover_usb_serial


def test_discovers_exactly_one_physical_usb_device(monkeypatch) -> None:
    monkeypatch.setattr(
        "operator_harness.device._run_adb",
        lambda args: (
            "List of devices attached\n"
            "42151 device usb:3-1 product:akita model:Pixel_8a\n"
        ),
    )

    assert discover_usb_serial() == "42151"


def test_rejects_ambiguous_usb_devices(monkeypatch) -> None:
    monkeypatch.setattr(
        "operator_harness.device._run_adb",
        lambda args: "List of devices attached\na device usb:1-1\nb device usb:1-2\n",
    )

    with pytest.raises(DeviceConnectionError, match="exactly one"):
        discover_usb_serial()


def test_adb_oracle_distinguishes_home_workspace_from_app_drawer(monkeypatch) -> None:
    outputs = iter(
        (
            "topResumedActivity=ActivityRecord{1 u0 launcher/.Home t8}\n",
            "launcher/.Home\n",
            "StateManager:\n  mState:AllApps\n",
        )
    )
    monkeypatch.setattr(
        "operator_harness.device._run_adb", lambda args: next(outputs)
    )

    state = AdbStateOracle("42151").state()

    assert state.home_visible is False
    assert state.launcher_state == "AllApps"


@pytest.mark.asyncio
async def test_reset_home_uses_portal_keys_until_oracle_is_verified() -> None:
    class Device:
        def __init__(self) -> None:
            self.keys = []

        async def key(self, name):
            self.keys.append(name)

        async def wait(self, seconds):
            pass

    class Oracle:
        def __init__(self) -> None:
            self.states = iter(
                (
                    AndroidState("app", "app/.Main", "launcher", None),
                    AndroidState("launcher", "launcher/.Home", "launcher", "AllApps"),
                    AndroidState("launcher", "launcher/.Home", "launcher", "Normal"),
                )
            )

        def state(self):
            return next(self.states)

    session = PortalDeviceSession(DeviceConfig(serial="42151"))
    session.device = Device()
    session.oracle = Oracle()

    state = await session.reset_home()

    assert state.home_visible is True
    assert session.device.keys == ["home", "back"]
