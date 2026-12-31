# Operator

Operator is a thin Python MCP server over the public Android device SDK and the Android Portal. It provides deterministic device tools; the consuming MCP-capable model owns planning, memory, tool selection, verification, completion, retries, recovery policy, authorization, and escalation.

Operator does not contain a model provider, candidate selector, agent loop, verifier, benchmark runner, task history, or intent-aware fallback. Server state is limited to active device connections plus bounded, short-lived snapshot and binary-resource references.

## Development container

All development and validation runs inside the repository devcontainer.

```bash
uv sync --all-groups
uv run pytest
uv run ruff check .
uv run mypy
```

The container exposes USB ADB devices without privileged mode and persists the ADB key under `.operator-adb/`.

## Run

The default transport is stdio:

```bash
uv run operator
```

Optional configuration:

```bash
OPERATOR_MCP_TRANSPORT=stdio
OPERATOR_SNAPSHOT_TTL_SECONDS=120
OPERATOR_ARTIFACT_TTL_SECONDS=300
```

`OPERATOR_MCP_TRANSPORT` may be `stdio`, `sse`, or `streamable-http`.

A generic MCP client configuration is:

```json
{
  "mcpServers": {
    "operator": {
      "command": "uv",
      "args": ["--directory", "/path/to/operator", "run", "operator"]
    }
  }
}
```

## Contract

Lifecycle:

- `operator.connected_devices`, `operator.connect`, `operator.disconnect`
- `operator.device_info`, `operator.capabilities`, `operator.recover`

Observation:

- `operator.snapshot` returns a snapshot ID, foreground app/activity evidence, display and coordinate metadata, focus/keyboard state, and compact visible accessibility by default.
- Screenshots, full accessibility fields, invisible elements, and raw diagnostics are independent opt-in flags.
- `operator.screenshot` returns visual MCP image content only.
- Element references are scoped to the latest snapshot for a connection and fail explicitly when stale or expired.

Input:

- `operator.tap`, `operator.tap_element`, `operator.swipe`, `operator.drag`
- `operator.type_text`, `operator.type_secret`, `operator.clear_input`
- `operator.press_key`, `operator.wait`

Apps and links:

- `operator.list_apps`, `operator.start_app`, `operator.stop_app`
- `operator.install_app`, `operator.uninstall_app`, `operator.open_deep_link`

Files and clipboard:

- `operator.list_files`, `operator.push_file`, `operator.pull_file`, `operator.delete_file`
- `operator.get_clipboard`, `operator.set_clipboard`

`operator.pull_file` returns a bounded, expiring MCP resource link rather than embedding unbounded binary data in JSON. Inline `operator.push_file` data is limited to 1 MiB; larger inputs use a source path visible to the server.

Environment and network:

- `operator.get_locale`, `operator.set_locale`
- `operator.get_timezone`, `operator.set_timezone`
- `operator.get_location`, `operator.set_location`, `operator.reset_location`
- `operator.device_time`, `operator.grant_permission`
- `operator.proxy_status`, `operator.set_proxy`, `operator.clear_proxy`

Public SDK maintenance and extension points:

- `operator.disable_portal_keyboard`
- `operator.execute_script`

Every tool validates its typed MCP arguments, resolves a connection or snapshot handle, calls the corresponding public SDK method, and deterministically serializes the result. SDK and Portal failures propagate as MCP tool errors. Operator never converts element actions to coordinate actions, Portal failures to raw ADB actions, or failed calls to success-shaped results.

## Device setup

1. Connect and authorize a physical Android device over USB ADB.
2. Install and configure the Android Portal required by the upstream device SDK.
3. Enable its accessibility service and keyboard when those capabilities are needed.
4. Start Operator in the devcontainer and call `operator.connected_devices` followed by `operator.connect`.

## Upstream naming boundary

The owned distribution, executable, configuration, logs, documentation, and MCP tools use the Operator name. The internal import module is `operator_mcp` because Python's standard library already owns the immutable `operator` module name. The external immutable dependency identifiers `mobilerun-core` / `mobilerun_core`, its transitive `mobilerun-sdk`, and the Android package identifier `com.mobilerun.portal` remain because they are published upstream identities required for compatibility; Operator does not wrap them in a duplicate runtime abstraction.
