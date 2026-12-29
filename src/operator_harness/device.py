"""Physical USB/ADB + hardened Portal device connection."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from typing import Any, Self

from mobilerun_core import AsyncDevice, AsyncMobilerun

from operator_harness.config import DeviceConfig


class DeviceConnectionError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class AndroidState:
    resumed_package: str
    resumed_component: str
    home_package: str
    launcher_state: str | None

    @property
    def home_visible(self) -> bool:
        return (
            self.resumed_package == self.home_package
            and self.launcher_state == "Normal"
        )


class AdbStateOracle:
    """Independent package/activity oracle; actions remain Portal-owned."""

    def __init__(self, serial: str) -> None:
        self.serial = serial

    def state(self) -> AndroidState:
        activities = self._shell("dumpsys", "activity", "activities")
        resumed = re.search(
            r"topResumedActivity=ActivityRecord\{[^}]*\su\d+\s+"
            r"(?P<component>[A-Za-z0-9._]+/[A-Za-z0-9._$]+)\s",
            activities,
        )
        if resumed is None:
            raise DeviceConnectionError("ADB returned no resumed Android component")
        component = resumed.group("component")
        package = component.split("/", 1)[0]
        home_output = self._shell(
            "cmd",
            "package",
            "resolve-activity",
            "--brief",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.HOME",
        )
        home_components = [
            line.strip()
            for line in home_output.splitlines()
            if re.fullmatch(r"[A-Za-z0-9._]+/[A-Za-z0-9._$]+", line.strip())
        ]
        if not home_components:
            raise DeviceConnectionError("ADB returned no Home component")
        home_package = home_components[-1].split("/", 1)[0]
        launcher_state = None
        if package == home_package:
            launcher = self._shell("dumpsys", "activity", home_package)
            match = re.search(
                r"^\s*StateManager:\s*$.*?^\s*mState:(?P<state>[A-Za-z0-9_]+)\s*$",
                launcher,
                flags=re.MULTILINE | re.DOTALL,
            )
            launcher_state = match.group("state") if match else None
        return AndroidState(package, component, home_package, launcher_state)

    def _shell(self, *args: str) -> str:
        return _run_adb(("-s", self.serial, "shell", *args))


def discover_usb_serial() -> str:
    output = _run_adb(("devices", "-l"))
    devices: list[str] = []
    for line in output.splitlines()[1:]:
        fields = line.split()
        if len(fields) >= 2 and fields[1] == "device" and any(
            item.startswith("usb:") for item in fields[2:]
        ):
            devices.append(fields[0])
    if len(devices) != 1:
        raise DeviceConnectionError(
            f"expected exactly one authorized physical USB/ADB device, found {len(devices)}"
        )
    return devices[0]


def _run_adb(args: tuple[str, ...]) -> str:
    try:
        completed = subprocess.run(
            ("adb", *args),
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise DeviceConnectionError("ADB command failed") from error
    return completed.stdout


class PortalDeviceSession:
    def __init__(
        self,
        config: DeviceConfig,
        *,
        hitl_gate: Any = None,
    ) -> None:
        self.config = config
        self._hitl_gate = hitl_gate
        self.serial = config.serial or discover_usb_serial()
        self.oracle = AdbStateOracle(self.serial)
        self._runtime: AsyncMobilerun | None = None
        self.device: AsyncDevice | None = None

    async def __aenter__(self) -> Self:
        runtime = AsyncMobilerun(hitl_gate=self._hitl_gate)
        await runtime.__aenter__()
        try:
            device = await runtime.connect(
                self.serial,
                portal_mode=self.config.portal_mode,
                use_tcp=False,
            )
        except Exception as error:
            await runtime.__aexit__(type(error), error, error.__traceback__)
            raise DeviceConnectionError(
                "Portal connection failed; verify USB debugging and Portal services"
            ) from None
        self._runtime = runtime
        self.device = device
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        if self._runtime is not None:
            await self._runtime.__aexit__(*exc_info)
        self._runtime = None
        self.device = None

    async def reset_home(self, attempts: int = 4) -> AndroidState:
        if self.device is None:
            raise DeviceConnectionError("Portal device is not connected")
        for _ in range(attempts):
            state = self.oracle.state()
            if state.home_visible:
                return state
            await self.device.key("back" if state.resumed_package == state.home_package else "home")
            await self.device.wait(0.25)
        state = self.oracle.state()
        if not state.home_visible:
            raise DeviceConnectionError("could not establish the verified Home workspace")
        return state
