# Experimental Python Operator Harness

This repository contains a deliberately small, pure-Python scratch harness for
testing operator-loop ideas. It is not a generic agent runtime and does not yet
control a phone, connect to NanoKVM, download models, or start vLLM.

The selected interactive path will connect to NanoKVM directly: HTTP is used
for login, followed by persistent MJPEG and WebSocket transports. NanoKVM MCP
is explicitly out of scope for this path.

NanoKVM connection values belong in the repository-root `secrets.json` file
with `hostname`, `username`, and `password` string fields. That exact file is
git-ignored. Code keeps only its path in ordinary configuration and calls
`load_nanokvm_credentials` only when connection establishment is explicitly
requested; loaded values must never enter model requests, logs, traces,
fixtures, or external services.

VS Code launch configurations use the devcontainer interpreter to start the
interactive harness, inspect the local connection configuration, run focused
harness tests, or run the full suite. Launching the harness starts a persistent
terminal prompt that accepts one natural-language command at a time and streams
structured progress events before returning to the prompt. For example, `open
youtube and search for <foo>` is passed unchanged as one opaque task. The harness
does not parse it into a hard-coded YouTube workflow; once the execution pieces
exist, UI-TARS `MOBILE_USE` will observe the screen and choose each action
dynamically. `exit` and `quit` stop the prompt cleanly. Until frame acquisition,
UI-TARS inference, NanoKVM transport,
device actions, and verification are implemented, the placeholder runner marks
those stages unavailable and terminates each command as failed rather than
faking success.

The launch configurations pass only the `secrets.json` path. The interactive
placeholder never loads it. The explicit inspection command loads the file,
emits no values, and makes no network connection.

The model-facing contract explicitly targets the UI-TARS `MOBILE_USE` profile.
Its accepted action vocabulary is `click`, `long_press`, `type`, `scroll`,
`open_app`, `drag`, `press_home`, `press_back`, and `finished`. The scaffold only
models and validates those actions; it does not yet run inference, parse model
output, or execute actions on a device.

The initial package defines only the contracts and immutable value objects
needed to compose experiments:

- `FrameSource` acquires frames.
- `ModelClient` turns an instruction and frame into a model response.
- `Device` performs explicit device actions.
- `Geometry` maps points between coordinate spaces.
- `Verifier` evaluates the result of an attempted step.
- `AgentLoop` owns an experiment's orchestration policy.

## Development

Open the repository in its devcontainer, then run:

```bash
uv sync --group dev
uv run pytest
```

The devcontainer setup supports both ordinary clones and Git worktrees. It
bind-mounts the shared Git directory when the checkout is a linked worktree so
Git commands continue to work from inside the container.
