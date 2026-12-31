# Operator

Operator is a thin Python MCP server over the public Android device SDK and the Android Portal. It provides deterministic device tools; the consuming MCP-capable model owns planning, memory, tool selection, verification, completion, retries, recovery policy, authorization, and escalation.

Operator does not contain a model provider, candidate selector, agent loop, verifier, benchmark runner, task history, or intent-aware fallback. Server state is limited to active device connections plus bounded, short-lived snapshot and binary-resource references.

## Install

Install the canonical `operator-mcp` executable from PyPI in one command:

```bash
pipx install operator-mcp
```

PyPI provides normal latest-version semantics. The project is not claiming that a PyPI release exists until publishing is completed. Once versions are published, install or move to an exact immutable version with:

```bash
pipx install 'operator-mcp==0.1.0'
pipx install --force 'operator-mcp==0.2.0'
```

Upgrade an unpinned installation to the latest published version with:

```bash
pipx upgrade operator-mcp
```

Immutable Git tags are the source-install alternative:

```bash
pipx install 'git+https://github.com/aniongithub/operator-mcp.git@v0.1.0'
```

Release tags use `v<version>` while Python package metadata uses the corresponding PEP 440 version without the `v` prefix. The example tag becomes valid when it is published; this repository does not claim that it exists yet. A checked-out revision or downloaded release wheel also works:

```bash
pipx install /path/to/operator
pipx install ./operator_mcp-0.1.0-py3-none-any.whl
```

Operator requires Python 3.12 or 3.13, an accessible Android device backend, and the platform prerequisites required by the upstream device SDK. The devcontainer is not required at runtime.

## Configure an MCP client

The default transport is stdio. After the one-line pipx installation, a generic MCP client configuration is:

```json
{
  "mcpServers": {
    "operator": {
      "command": "operator-mcp"
    }
  }
}
```

Optional configuration:

```bash
OPERATOR_MCP_TRANSPORT=stdio
OPERATOR_SNAPSHOT_TTL_SECONDS=120
OPERATOR_ARTIFACT_TTL_SECONDS=300
```

`OPERATOR_MCP_TRANSPORT` may be `stdio`, `sse`, or `streamable-http`.

## Development container

The repository's declarative devcontainer is required for development, dependency changes, builds, and tests. Its image pins Python 3.12.8 and installs the hashed pip dependency lock globally, without a redundant project virtual environment.

```bash
python -m pytest
ruff check .
mypy
python -m build
```

When development dependencies change, edit `requirements-dev.in`, regenerate `requirements-dev.txt` with `pip-compile --allow-unsafe --generate-hashes --strip-extras requirements-dev.in`, and rebuild the devcontainer. The container exposes USB ADB devices without privileged mode and persists the ADB key under `.operator-adb/`.

## Repository automation and release setup

GitHub Actions has exactly two event surfaces:

- PR CI runs only for pull requests targeting `main` when the head is this repository and both the PR author and actor are the repository owner. Fork and non-owner PRs execute no repository code. The job has read-only contents permission and validates in the declarative devcontainer.
- Release publishing runs only for a GitHub `release` event with activity type `created`. The release and immutable `v<PEP440-version>` tag must be created by the repository owner from `main`. The workflow checks out the tag, verifies its commit is on `main`, verifies the tag equals package metadata, validates and builds in the devcontainer, attaches the wheel and sdist to the GitHub Release, and publishes those exact distributions through PyPI Trusted Publishing.

Repository files cannot configure GitHub or PyPI policy. Before releasing, an owner must configure:

1. A protected GitHub environment named `pypi`, restricted to the owner as required reviewer and to release tags matching `v*`.
2. A PyPI Trusted Publisher for project `operator-mcp`, owner `aniongithub`, repository `operator-mcp`, workflow `release.yml`, environment `pypi`.
3. A GitHub ruleset protecting `main` and immutable `v*` tags, restricting tag creation and deletion to repository owners and preventing force updates.
4. Repository Actions settings that allow the pinned actions used by these workflows.

The repository does not claim that the protected environment, rulesets, Trusted Publisher, PyPI project, release, or tag exists until it is configured on the respective service. Create a non-draft, non-prerelease GitHub Release targeting `main`; its `created` event starts publishing.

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
