# Experimental Python Operator Harness

This repository contains a deliberately small, pure-Python scratch harness for
testing operator-loop ideas. It is not a generic agent runtime and does not yet
control a phone, connect to NanoKVM, download models, or start vLLM.

The selected interactive path will connect to NanoKVM directly: HTTP is used
for login, followed by persistent MJPEG and WebSocket transports. NanoKVM MCP
is explicitly out of scope for this path.

NanoKVM credentials belong in a local `nanokvm.credentials.json` file with
`username` and `password` string fields. That file and common alternate names
are git-ignored. Code must keep only its path in ordinary configuration and call
`load_nanokvm_credentials` at connection establishment; credentials must never
enter model requests, logs, traces, fixtures, or external services.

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
