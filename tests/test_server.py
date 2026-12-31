from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ImageContent
from mobilerun_core import (
    DeviceDescriptor,
    Element,
    FocusEvidence,
    Observation,
    PhoneState,
    ScreenGeometry,
)

from operator_mcp.server import Connection, OperatorState, create_server


class FakeDevice:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []
        self.observations: list[Observation] = [make_observation("obs-1")]
        self.capabilities = {"tap": True, "portal": True}
        self.proxy_types = ("http",)
        self.observation_format = "portal"
        self.closed = False

    def info(self) -> DeviceDescriptor:
        return DeviceDescriptor("pixel", backend="local-android-adb", platform="android", state="device")

    def native_actions(self) -> dict[str, Any]:
        return {"tap": {"supported": True}}

    async def observe(self, *, screenshot: bool = False) -> Observation:
        self.calls.append(("observe", (), {"screenshot": screenshot}))
        observation = self.observations.pop(0)
        if screenshot:
            return Observation(
                **{
                    **{field: getattr(observation, field) for field in observation.__dataclass_fields__},
                    "screenshot": b"\x89PNG\r\n\x1a\nimage",
                }
            )
        return observation

    async def tap(self, x: int, y: int) -> None:
        self.calls.append(("tap", (x, y), {}))

    async def tap_element(self, element: Element) -> tuple[int, int]:
        self.calls.append(("tap_element", (element,), {}))
        if element.observation_id != "obs-2":
            raise RuntimeError("runtime rejected stale element")
        return element.center or (0, 0)

    async def screenshot_bytes(self, *, hide_overlay: bool, save: bool) -> bytes:
        self.calls.append(("screenshot_bytes", (), {"hide_overlay": hide_overlay, "save": save}))
        return b"\x89PNG\r\n\x1a\nimage"

    async def recover_portal(self) -> None:
        self.calls.append(("recover_portal", (), {}))

    async def pull_file(self, device_path: str) -> bytes:
        self.calls.append(("pull_file", (device_path,), {}))
        return b"binary-device-data"

    async def aclose(self, *, _once: bool = False) -> None:
        self.closed = True


class FakeRuntime:
    def __init__(self, device: FakeDevice) -> None:
        self.device = device
        self.connect_calls: list[tuple[Any, dict[str, Any]]] = []

    async def connect(self, device_id=None, **kwargs):
        self.connect_calls.append((device_id, kwargs))
        return self.device

    async def list_devices(self, **kwargs):
        return [self.device]

    async def __aexit__(self, *args):
        return None


def make_observation(observation_id: str) -> Observation:
    visible = Element(
        device_id="pixel",
        observation_id=observation_id,
        node_id=(0,),
        parent_id=None,
        child_ids=((0, 0),),
        class_name="android.widget.Button",
        text="Continue",
        bounds=(10, 20, 110, 80),
        visible=True,
        enabled=True,
        clickable=True,
    )
    hidden = Element(
        device_id="pixel",
        observation_id=observation_id,
        node_id=(0, 0),
        parent_id=(0,),
        child_ids=(),
        text="Hidden diagnostic text",
        bounds=(0, 0, 1, 1),
        visible=False,
    )
    return Observation(
        timestamp=datetime(2026, 12, 30, tzinfo=UTC),
        source_format="portal",
        focused_app="Settings",
        focused_input=None,
        focus_evidence=FocusEvidence.NOT_FOCUSED,
        elements=(visible, hidden),
        geometry=ScreenGeometry(screenshot_size=(1080, 2400), input_size=(1080, 2400)),
        screenshot=None,
        device_id="pixel",
        observation_id=observation_id,
        phone_state=PhoneState(
            current_app="Settings",
            package_name="com.android.settings",
            activity_name=".Settings",
            keyboard_visible=False,
            editable=False,
        ),
        raw_state={"private": "diagnostic"},
    )


def configured_server(*, ttl: float = 120.0):
    device = FakeDevice()
    runtime = FakeRuntime(device)
    state = OperatorState(runtime, snapshot_ttl_seconds=ttl)
    server = create_server(state)
    return server, state, runtime, device


@pytest.mark.asyncio
async def test_tool_discovery_exposes_plain_operator_contract_and_typed_options() -> None:
    server, *_ = configured_server()
    tools = {tool.name: tool for tool in await server.list_tools()}

    assert len(tools) == 43
    assert "operator.snapshot" in tools
    assert "operator.execute_script" in tools
    assert not any("model" in name or "agent" in name or "benchmark" in name for name in tools)
    snapshot_schema = tools["operator.snapshot"].inputSchema
    assert snapshot_schema["properties"]["screenshot"]["default"] is False
    assert snapshot_schema["properties"]["full_accessibility"]["default"] is False
    assert snapshot_schema["properties"]["raw_diagnostics"]["default"] is False


@pytest.mark.asyncio
async def test_lifecycle_returns_opaque_handle_and_delegates_connection_options() -> None:
    server, state, runtime, device = configured_server()

    result = await server.call_tool(
        "operator.connect",
        {"device_id": "pixel", "portal_mode": "required", "humanize": True},
    )
    payload = result[1]
    handle = payload["connection"]

    assert handle in state.connections
    assert runtime.connect_calls == [
        ("pixel", {"portal_mode": "required", "use_tcp": False, "humanize": True})
    ]

    await server.call_tool("operator.disconnect", {"connection": handle})
    assert device.closed is True
    assert handle not in state.connections


@pytest.mark.asyncio
async def test_snapshot_defaults_are_lightweight_and_never_capture_screenshot() -> None:
    server, state, _, device = configured_server()
    state.connections["c"] = Connection("c", device)

    result = await server.call_tool("operator.snapshot", {"connection": "c"})
    payload = result[1]

    assert device.calls == [("observe", (), {"screenshot": False})]
    assert "screenshot" not in payload
    assert "raw_diagnostics" not in payload
    assert len(payload["accessibility"]) == 1
    assert payload["accessibility"][0]["text"] == "Continue"
    assert "raw" not in payload["accessibility"][0]


@pytest.mark.asyncio
async def test_snapshot_explicit_options_are_independent() -> None:
    server, state, _, device = configured_server()
    state.connections["c"] = Connection("c", device)

    result = await server.call_tool(
        "operator.snapshot",
        {
            "connection": "c",
            "screenshot": True,
            "full_accessibility": True,
            "include_invisible": True,
            "raw_diagnostics": True,
        },
    )
    payload = result[1]

    assert device.calls == [("observe", (), {"screenshot": True})]
    assert payload["screenshot"]["type"] == "resource_link"
    assert payload["screenshot"]["uri"].startswith("operator://binary/")
    assert payload["raw_diagnostics"] == {"private": "diagnostic"}
    assert len(payload["accessibility"]) == 2


@pytest.mark.asyncio
async def test_screenshot_is_visual_only_content() -> None:
    server, state, _, device = configured_server()
    state.connections["c"] = Connection("c", device)

    result = await server.call_tool("operator.screenshot", {"connection": "c"})

    assert len(result) == 1
    assert isinstance(result[0], ImageContent)
    assert device.calls == [("screenshot_bytes", (), {"hide_overlay": True, "save": False})]


@pytest.mark.asyncio
async def test_element_references_expire_when_a_new_snapshot_is_captured() -> None:
    server, state, _, device = configured_server()
    state.connections["c"] = Connection("c", device)
    device.observations = [make_observation("obs-1"), make_observation("obs-2")]

    first = (await server.call_tool("operator.snapshot", {"connection": "c"}))[1]
    old_ref = first["accessibility"][0]["ref"]
    second = (await server.call_tool("operator.snapshot", {"connection": "c"}))[1]
    current_ref = second["accessibility"][0]["ref"]

    with pytest.raises(ToolError, match="stale"):
        await server.call_tool(
            "operator.tap_element", {"connection": "c", "element_ref": old_ref}
        )

    result = await server.call_tool(
        "operator.tap_element", {"connection": "c", "element_ref": current_ref}
    )
    assert result[1]["point"] == [60, 50]
    assert device.calls[-1][0] == "tap_element"


@pytest.mark.asyncio
async def test_pull_file_returns_bounded_binary_resource() -> None:
    server, state, _, device = configured_server()
    state.connections["c"] = Connection("c", device)

    result = await server.call_tool(
        "operator.pull_file", {"connection": "c", "device_path": "/sdcard/report.bin"}
    )
    link = result[1]
    contents = list(await server.read_resource(link["uri"]))

    assert link["type"] == "resource_link"
    assert link["size"] == len(b"binary-device-data")
    assert contents[0].content == b"binary-device-data"


@pytest.mark.asyncio
async def test_direct_sdk_failure_is_not_converted_to_success() -> None:
    server, state, _, device = configured_server()
    state.connections["c"] = Connection("c", device)

    async def fail_tap(x: int, y: int) -> None:
        raise RuntimeError("portal unavailable")

    device.tap = fail_tap  # type: ignore[method-assign]

    with pytest.raises(ToolError, match="portal unavailable"):
        await server.call_tool("operator.tap", {"connection": "c", "x": 1, "y": 2})
