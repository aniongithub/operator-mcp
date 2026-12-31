"""Official MCP composition layer over the public Python device runtime."""

from __future__ import annotations

import base64
import os
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, fields, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Literal, cast

os.environ.setdefault("DO_NOT_TRACK", "1")

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.utilities.types import Image
from mcp.types import ResourceLink
from mobilerun_core import (
    AsyncDevice,
    AsyncMobilerun,
    ConnectProxyRef,
    Element,
    HttpProxy,
    Observation,
    Secret,
    Socks5Proxy,
)


class OperatorError(RuntimeError):
    """Explicit MCP contract failure."""


@dataclass(slots=True)
class Connection:
    handle: str
    device: AsyncDevice
    latest_snapshot_id: str | None = None


@dataclass(slots=True)
class SnapshotReference:
    snapshot_id: str
    connection_handle: str
    observation: Observation
    expires_at: float


@dataclass(slots=True)
class BinaryArtifact:
    artifact_id: str
    data: bytes
    mime_type: str
    name: str
    expires_at: float


class OperatorState:
    """Only active connections and bounded, short-lived evidence references."""

    def __init__(
        self,
        runtime: AsyncMobilerun | None = None,
        *,
        snapshot_ttl_seconds: float = 120.0,
        artifact_ttl_seconds: float = 300.0,
        max_snapshots: int = 32,
        max_artifacts: int = 16,
    ) -> None:
        if snapshot_ttl_seconds <= 0 or artifact_ttl_seconds <= 0:
            raise ValueError("reference TTLs must be positive")
        if max_snapshots <= 0 or max_artifacts <= 0:
            raise ValueError("reference limits must be positive")
        self.runtime = runtime or AsyncMobilerun()
        self.snapshot_ttl_seconds = snapshot_ttl_seconds
        self.artifact_ttl_seconds = artifact_ttl_seconds
        self.max_snapshots = max_snapshots
        self.max_artifacts = max_artifacts
        self.connections: dict[str, Connection] = {}
        self.snapshots: OrderedDict[str, SnapshotReference] = OrderedDict()
        self.artifacts: OrderedDict[str, BinaryArtifact] = OrderedDict()
        self._started = runtime is not None

    async def start(self) -> None:
        if not self._started:
            await self.runtime.__aenter__()
            self._started = True

    async def close(self) -> None:
        for connection in tuple(self.connections.values()):
            await connection.device.aclose()
        self.connections.clear()
        self.snapshots.clear()
        self.artifacts.clear()
        if self._started:
            await self.runtime.__aexit__(None, None, None)
            self._started = False

    def connection(self, handle: str) -> Connection:
        connection = self.connections.get(handle)
        if connection is None:
            raise OperatorError(f"unknown connection handle: {handle}")
        return connection

    def add_snapshot(self, handle: str, observation: Observation) -> SnapshotReference:
        self._prune()
        connection = self.connection(handle)
        snapshot_id = uuid.uuid4().hex
        reference = SnapshotReference(
            snapshot_id=snapshot_id,
            connection_handle=handle,
            observation=observation,
            expires_at=time.monotonic() + self.snapshot_ttl_seconds,
        )
        self.snapshots[snapshot_id] = reference
        connection.latest_snapshot_id = snapshot_id
        while len(self.snapshots) > self.max_snapshots:
            self.snapshots.popitem(last=False)
        return reference

    def resolve_element(self, handle: str, element_ref: str) -> Element:
        self._prune()
        try:
            snapshot_id, encoded_node = element_ref.split(":", 1)
        except ValueError as error:
            raise OperatorError("element_ref must be '<snapshot_id>:<node_path>'") from error
        connection = self.connection(handle)
        reference = self.snapshots.get(snapshot_id)
        if reference is None or reference.connection_handle != handle:
            raise OperatorError("element reference is expired, stale, or belongs to another connection")
        if connection.latest_snapshot_id != snapshot_id:
            raise OperatorError("element reference is stale; capture a new snapshot and retry")
        try:
            node_id = tuple(int(part) for part in encoded_node.split(".") if part)
        except ValueError as error:
            raise OperatorError("element reference contains an invalid node path") from error
        element = next(
            (item for item in reference.observation.all_elements if item.node_id == node_id),
            None,
        )
        if element is None:
            raise OperatorError("element reference does not exist in its snapshot")
        return element

    def add_artifact(self, data: bytes, *, mime_type: str, name: str) -> ResourceLink:
        self._prune()
        artifact_id = uuid.uuid4().hex
        artifact = BinaryArtifact(
            artifact_id=artifact_id,
            data=data,
            mime_type=mime_type,
            name=name,
            expires_at=time.monotonic() + self.artifact_ttl_seconds,
        )
        self.artifacts[artifact_id] = artifact
        while len(self.artifacts) > self.max_artifacts:
            self.artifacts.popitem(last=False)
        return ResourceLink(
            type="resource_link",
            name=name,
            uri=cast(Any, f"operator://binary/{artifact_id}"),
            mimeType=mime_type,
            size=len(data),
        )

    def artifact(self, artifact_id: str) -> BinaryArtifact:
        self._prune()
        artifact = self.artifacts.get(artifact_id)
        if artifact is None:
            raise OperatorError(f"unknown or expired binary resource: {artifact_id}")
        return artifact

    def _prune(self) -> None:
        now = time.monotonic()
        for key in tuple(self.snapshots):
            if self.snapshots[key].expires_at <= now:
                del self.snapshots[key]
        for key in tuple(self.artifacts):
            if self.artifacts[key].expires_at <= now:
                del self.artifacts[key]


def _serialize(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): _serialize(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set)):
        return [_serialize(item) for item in value]
    if is_dataclass(value):
        return {field.name: _serialize(getattr(value, field.name)) for field in fields(value)}
    return str(value)


def _node_ref(snapshot_id: str, element: Element) -> str:
    return f"{snapshot_id}:{'.'.join(str(part) for part in element.node_id)}"


def _element(snapshot_id: str, value: Element, *, full: bool) -> dict[str, Any]:
    compact = {
        "ref": _node_ref(snapshot_id, value),
        "text": value.text,
        "content_description": value.content_description,
        "resource_id": value.resource_id,
        "class_name": value.class_name,
        "bounds": _serialize(value.bounds),
        "visible": value.visible,
        "enabled": value.enabled,
        "clickable": value.clickable,
        "editable": value.editable,
        "focused": value.focused,
        "checked": value.checked,
    }
    if not full:
        return {key: item for key, item in compact.items() if item is not None}
    expanded = asdict(value)
    expanded.pop("raw", None)
    expanded["ref"] = compact["ref"]
    return _serialize(expanded)


def _snapshot_payload(
    reference: SnapshotReference,
    *,
    full_accessibility: bool,
    include_invisible: bool,
    raw_diagnostics: bool,
    screenshot_resource: ResourceLink | None,
) -> dict[str, Any]:
    observation = reference.observation
    elements = observation.all_elements if full_accessibility else (observation.elements or ())
    if not include_invisible:
        elements = tuple(element for element in elements if element.visible is not False)
    payload: dict[str, Any] = {
        "snapshot_id": reference.snapshot_id,
        "timestamp": observation.timestamp.isoformat(),
        "foreground": {
            "app": observation.focused_app,
            "current_app": observation.phone_state.current_app if observation.phone_state else None,
            "package": observation.phone_state.package_name if observation.phone_state else None,
            "activity": observation.phone_state.activity_name if observation.phone_state else None,
        },
        "display": _serialize(observation.geometry),
        "focus": {
            "evidence": observation.focus_evidence.value,
            "focused_text": observation.focused_text,
            "keyboard_visible": observation.phone_state.keyboard_visible if observation.phone_state else None,
            "editable": observation.phone_state.editable if observation.phone_state else None,
            "focused_element_ref": (
                _node_ref(reference.snapshot_id, observation.focused_input)
                if observation.focused_input is not None
                else None
            ),
        },
        "accessibility": [_element(reference.snapshot_id, item, full=full_accessibility) for item in elements],
    }
    if raw_diagnostics:
        payload["raw_diagnostics"] = _serialize(observation.raw_state)
    if screenshot_resource is not None:
        payload["screenshot"] = screenshot_resource
    return payload


def _proxy(
    kind: Literal["http", "socks5", "connect"],
    host: str | None,
    port: int | None,
    reference: str | None,
    username: str | None,
    password: str | None,
) -> HttpProxy | Socks5Proxy | ConnectProxyRef:
    if kind == "connect":
        if not reference:
            raise OperatorError("reference is required for a connect proxy")
        return ConnectProxyRef(reference)
    if not host or port is None:
        raise OperatorError("host and port are required for HTTP and SOCKS5 proxies")
    if kind == "http":
        return HttpProxy(host, port)
    return Socks5Proxy(
        host,
        port,
        user=Secret(username) if username is not None else None,
        password=Secret(password) if password is not None else None,
    )


def create_server(state: OperatorState | None = None) -> FastMCP[OperatorState]:
    state = state or OperatorState(
        snapshot_ttl_seconds=float(os.environ.get("OPERATOR_SNAPSHOT_TTL_SECONDS", "120")),
        artifact_ttl_seconds=float(os.environ.get("OPERATOR_ARTIFACT_TTL_SECONDS", "300")),
    )

    @asynccontextmanager
    async def lifespan(_: FastMCP[OperatorState]) -> AsyncIterator[OperatorState]:
        await state.start()
        try:
            yield state
        finally:
            await state.close()

    mcp = FastMCP(
        "Operator",
        instructions=(
            "Deterministic Android device tools. The MCP client owns planning, verification, "
            "recovery policy, authorization, and completion."
        ),
        lifespan=lifespan,
    )

    @mcp.resource("operator://binary/{artifact_id}", mime_type="application/octet-stream")
    async def binary_resource(artifact_id: str) -> bytes:
        return state.artifact(artifact_id).data

    @mcp.tool(name="operator.connected_devices")
    async def connected_devices() -> list[dict[str, Any]]:
        devices = await state.runtime.list_devices(scope="local", ready_only=False)
        try:
            return [_serialize(device.info()) for device in devices]
        finally:
            for device in devices:
                await device.aclose()

    @mcp.tool(name="operator.connect")
    async def connect(
        device_id: str | None = None,
        *,
        portal_mode: Literal["required"] = "required",
        humanize: bool = False,
    ) -> dict[str, Any]:
        device = await state.runtime.connect(
            device_id,
            portal_mode=portal_mode,
            use_tcp=False,
            humanize=humanize,
        )
        handle = uuid.uuid4().hex
        state.connections[handle] = Connection(handle, device)
        return {"connection": handle, "device": _serialize(device.info())}

    @mcp.tool(name="operator.disconnect")
    async def disconnect(connection: str) -> dict[str, bool]:
        entry = state.connection(connection)
        await entry.device.aclose()
        del state.connections[connection]
        for snapshot_id in tuple(state.snapshots):
            if state.snapshots[snapshot_id].connection_handle == connection:
                del state.snapshots[snapshot_id]
        return {"disconnected": True}

    @mcp.tool(name="operator.device_info")
    async def device_info(connection: str) -> dict[str, Any]:
        return _serialize(state.connection(connection).device.info())

    @mcp.tool(name="operator.capabilities")
    async def capabilities(connection: str) -> dict[str, Any]:
        device = state.connection(connection).device
        return {
            "capabilities": _serialize(device.capabilities),
            "native_actions": _serialize(device.native_actions()),
            "proxy_types": _serialize(device.proxy_types),
            "observation_format": device.observation_format,
        }

    @mcp.tool(name="operator.recover")
    async def recover(connection: str) -> dict[str, bool]:
        await state.connection(connection).device.recover_portal()
        return {"recovered": True}

    @mcp.tool(name="operator.snapshot")
    async def snapshot(
        connection: str,
        *,
        screenshot: bool = False,
        full_accessibility: bool = False,
        include_invisible: bool = False,
        raw_diagnostics: bool = False,
    ) -> dict[str, Any]:
        device = state.connection(connection).device
        observation = await device.observe(screenshot=screenshot)
        reference = state.add_snapshot(connection, observation)
        screenshot_resource = None
        if observation.screenshot is not None:
            screenshot_resource = state.add_artifact(
                observation.screenshot, mime_type="image/png", name=f"snapshot-{reference.snapshot_id}.png"
            )
        return _snapshot_payload(
            reference,
            full_accessibility=full_accessibility,
            include_invisible=include_invisible,
            raw_diagnostics=raw_diagnostics,
            screenshot_resource=screenshot_resource,
        )

    @mcp.tool(name="operator.screenshot")
    async def screenshot(connection: str, *, hide_overlay: bool = True) -> Image:
        data = await state.connection(connection).device.screenshot_bytes(
            hide_overlay=hide_overlay, save=False
        )
        return Image(data=data, format="png")

    @mcp.tool(name="operator.tap")
    async def tap(connection: str, x: int, y: int) -> dict[str, bool]:
        await state.connection(connection).device.tap(x, y)
        return {"completed": True}

    @mcp.tool(name="operator.tap_element")
    async def tap_element(connection: str, element_ref: str) -> dict[str, Any]:
        device = state.connection(connection).device
        point = await device.tap_element(state.resolve_element(connection, element_ref))
        return {"completed": True, "point": list(point)}

    @mcp.tool(name="operator.swipe")
    async def swipe(
        connection: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        duration_ms: int | None = None,
        hold_ms: int = 0,
    ) -> dict[str, bool]:
        await state.connection(connection).device.swipe(
            x1, y1, x2, y2, duration_ms, hold_ms=hold_ms
        )
        return {"completed": True}

    @mcp.tool(name="operator.drag")
    async def drag(
        connection: str,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        *,
        duration_ms: int | None = None,
    ) -> dict[str, bool]:
        await state.connection(connection).device.drag(x1, y1, x2, y2, duration_ms)
        return {"completed": True}

    @mcp.tool(name="operator.type_text")
    async def type_text(
        connection: str,
        text: str,
        *,
        clear: bool = False,
        humanize: bool | None = None,
        words_per_minute: int | None = None,
    ) -> dict[str, bool]:
        focused = await state.connection(connection).device.type(
            text, clear=clear, humanize=humanize, wpm=words_per_minute
        )
        return {"completed": True, "focus_confirmed": focused}

    @mcp.tool(name="operator.type_secret")
    async def type_secret(connection: str, secret: str, *, clear: bool = False) -> dict[str, bool]:
        await state.connection(connection).device.type_secret(Secret(secret), clear=clear)
        return {"completed": True}

    @mcp.tool(name="operator.clear_input")
    async def clear_input(connection: str) -> dict[str, bool]:
        await state.connection(connection).device.clear_input()
        return {"completed": True}

    @mcp.tool(name="operator.press_key")
    async def press_key(connection: str, key: str | int) -> dict[str, bool]:
        await state.connection(connection).device.key(key)
        return {"completed": True}

    @mcp.tool(name="operator.wait")
    async def wait(connection: str, seconds: float) -> dict[str, bool]:
        if seconds < 0:
            raise OperatorError("seconds must be non-negative")
        await state.connection(connection).device.wait(seconds)
        return {"completed": True}

    @mcp.tool(name="operator.list_apps")
    async def list_apps(
        connection: str,
        *,
        include_system_apps: bool = False,
        include_protected_apps: bool = False,
    ) -> list[dict[str, Any]]:
        apps = await state.connection(connection).device.list_apps(
            include_system_apps=include_system_apps,
            include_protected_apps=include_protected_apps,
        )
        return [_serialize(app) for app in apps]

    @mcp.tool(name="operator.start_app")
    async def start_app(connection: str, app_id: str, *, activity: str | None = None) -> dict[str, str]:
        component = await state.connection(connection).device.start_app(app_id, activity=activity)
        return {"component": component}

    @mcp.tool(name="operator.stop_app")
    async def stop_app(connection: str, app_id: str, *, clear_data: bool = False) -> dict[str, bool]:
        await state.connection(connection).device.stop_app(app_id, clear_data=clear_data)
        return {"completed": True}

    @mcp.tool(name="operator.install_app")
    async def install_app(
        connection: str,
        source: str,
        *,
        reinstall: bool = False,
        grant_permissions: bool = True,
        timeout_seconds: float = 180.0,
    ) -> dict[str, Any]:
        app = await state.connection(connection).device.install_app(
            source,
            reinstall=reinstall,
            grant_permissions=grant_permissions,
            timeout=timeout_seconds,
        )
        return _serialize(app)

    @mcp.tool(name="operator.uninstall_app")
    async def uninstall_app(connection: str, app_id: str) -> dict[str, bool]:
        await state.connection(connection).device.uninstall_app(app_id)
        return {"completed": True}

    @mcp.tool(name="operator.open_deep_link")
    async def open_deep_link(
        connection: str,
        deep_link: str,
        *,
        package_name: str | None = None,
        action: str | None = None,
    ) -> dict[str, bool]:
        await state.connection(connection).device.open_deep_link(
            deep_link, package_name=package_name, action=action
        )
        return {"completed": True}

    @mcp.tool(name="operator.list_files")
    async def list_files(connection: str, directory: str) -> list[dict[str, Any]]:
        entries = await state.connection(connection).device.list_files(directory)
        return [_serialize(entry) for entry in entries]

    @mcp.tool(name="operator.push_file")
    async def push_file(
        connection: str,
        device_path: str,
        *,
        base64_data: str | None = None,
        source_path: str | None = None,
        scan_media: bool = False,
    ) -> dict[str, bool]:
        if (base64_data is None) == (source_path is None):
            raise OperatorError("provide exactly one of base64_data or source_path")
        source: bytes | str
        if base64_data is not None:
            try:
                source = base64.b64decode(base64_data, validate=True)
            except ValueError as error:
                raise OperatorError("base64_data is not valid base64") from error
            if len(source) > 1024 * 1024:
                raise OperatorError("inline base64_data is limited to 1 MiB; use source_path")
        else:
            source = source_path or ""
        await state.connection(connection).device.push_file(source, device_path, scan_media=scan_media)
        return {"completed": True}

    @mcp.tool(name="operator.pull_file")
    async def pull_file(connection: str, device_path: str) -> ResourceLink:
        data = await state.connection(connection).device.pull_file(device_path)
        name = device_path.rstrip("/").rsplit("/", 1)[-1] or "device-file"
        return state.add_artifact(data, mime_type="application/octet-stream", name=name)

    @mcp.tool(name="operator.delete_file")
    async def delete_file(connection: str, device_path: str) -> dict[str, bool]:
        await state.connection(connection).device.delete_file(device_path)
        return {"completed": True}

    @mcp.tool(name="operator.get_clipboard")
    async def get_clipboard(connection: str) -> dict[str, str]:
        return {"text": await state.connection(connection).device.get_clipboard()}

    @mcp.tool(name="operator.set_clipboard")
    async def set_clipboard(connection: str, text: str) -> dict[str, bool]:
        await state.connection(connection).device.set_clipboard(text)
        return {"completed": True}

    @mcp.tool(name="operator.get_locale")
    async def get_locale(connection: str) -> dict[str, str]:
        return {"locale": await state.connection(connection).device.get_locale()}

    @mcp.tool(name="operator.set_locale")
    async def set_locale(connection: str, locale: str) -> dict[str, bool]:
        await state.connection(connection).device.set_locale(locale)
        return {"completed": True}

    @mcp.tool(name="operator.get_timezone")
    async def get_timezone(connection: str) -> dict[str, str | None]:
        return {"timezone": await state.connection(connection).device.get_timezone()}

    @mcp.tool(name="operator.set_timezone")
    async def set_timezone(connection: str, timezone: str) -> dict[str, bool]:
        await state.connection(connection).device.set_timezone(timezone)
        return {"completed": True}

    @mcp.tool(name="operator.get_location")
    async def get_location(connection: str) -> dict[str, Any] | None:
        return _serialize(await state.connection(connection).device.get_location())

    @mcp.tool(name="operator.set_location")
    async def set_location(connection: str, latitude: float, longitude: float) -> dict[str, bool]:
        await state.connection(connection).device.set_location(latitude, longitude)
        return {"completed": True}

    @mcp.tool(name="operator.reset_location")
    async def reset_location(connection: str) -> dict[str, bool]:
        await state.connection(connection).device.reset_location()
        return {"completed": True}

    @mcp.tool(name="operator.device_time")
    async def device_time(connection: str) -> dict[str, str]:
        return {"time": await state.connection(connection).device.time()}

    @mcp.tool(name="operator.grant_permission")
    async def grant_permission(connection: str, package: str, permission: str) -> dict[str, bool]:
        await state.connection(connection).device.grant_permission(package, permission)
        return {"completed": True}

    @mcp.tool(name="operator.proxy_status")
    async def proxy_status(connection: str) -> dict[str, Any]:
        return _serialize(await state.connection(connection).device.proxy_status())

    @mcp.tool(name="operator.set_proxy")
    async def set_proxy(
        connection: str,
        kind: Literal["http", "socks5", "connect"],
        *,
        host: str | None = None,
        port: int | None = None,
        reference: str | None = None,
        username: str | None = None,
        password: str | None = None,
        replace: bool = False,
    ) -> dict[str, bool]:
        await state.connection(connection).device.set_proxy(
            _proxy(kind, host, port, reference, username, password), replace=replace
        )
        return {"completed": True}

    @mcp.tool(name="operator.clear_proxy")
    async def clear_proxy(connection: str) -> dict[str, bool]:
        await state.connection(connection).device.clear_proxy()
        return {"completed": True}

    @mcp.tool(name="operator.disable_portal_keyboard")
    async def disable_portal_keyboard(connection: str) -> dict[str, bool]:
        disabled = await state.connection(connection).device.disable_portal_keyboard()
        return {"disabled": disabled}

    @mcp.tool(name="operator.execute_script")
    async def execute_script(connection: str, javascript: str) -> dict[str, Any]:
        result = await state.connection(connection).device.execute_script(javascript)
        return {"result": _serialize(result)}

    return mcp


server = create_server()


def main() -> None:
    transport = os.environ.get("OPERATOR_MCP_TRANSPORT", "stdio")
    if transport not in {"stdio", "sse", "streamable-http"}:
        raise SystemExit("OPERATOR_MCP_TRANSPORT must be stdio, sse, or streamable-http")
    server.run(transport=transport)  # type: ignore[arg-type]
