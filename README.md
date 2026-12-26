# Experimental Python Operator Harness

This repository is a focused pure-Python experiment for deriving the eventual
Chassis mobile-operator contracts. It is not a parallel generic runtime.

The harness accepts opaque natural-language tasks such as `open youtube and
search for <foo>`. It does not encode task- or app-specific workflows. UI-TARS
`MOBILE_USE` observes the current phone frame and chooses each action dynamically.

## Runtime path

The direct interactive path contains:

- NanoKVM HTTP authentication using repository-root `secrets.json`.
- Persistent latest-frame MJPEG ingestion.
- Persistent WebSocket HID input using NanoKVM relative-mouse and keyboard reports.
- Frame-relative point calibration for click, long press, drag, and scroll.
- A local OpenAI-compatible UI-TARS `MOBILE_USE` client.
- Strict parsing of `click`, `long_press`, `type`, `scroll`, `open_app`, `drag`,
  `press_home`, `press_back`, and `finished`.
- An observe/infer/validate/act/settle/re-observe/verify loop.
- Terminal progress events with per-stage latency measurements and cancellation.
- Sanitized JSONL traces in `.operator-traces/`; tasks, frames, model text, typed
  content, cookies, and credentials are represented only by hashes or metadata.

NanoKVM MCP is explicitly out of scope. The harness does not download models or
start a model server. It requires an already-running local or private
OpenAI-compatible endpoint and refuses public model URLs so screenshots cannot
be sent to a remote service.

## Local configuration

`secrets.json` is git-ignored and must contain string values:

```json
{
  "hostname": "your-nanokvm.local",
  "username": "local-user",
  "password": "local-password"
}
```

Only the file path is kept in ordinary configuration. The file is loaded at
connection establishment, and hostname, username, password, cookies, and raw
secrets must never enter model requests, logs, traces, fixtures, or errors.

The local model defaults to `http://localhost:8000/v1` with served model name
`ui-tars`. Override these when needed:

```bash
export UI_TARS_BASE_URL=http://PRIVATE-LAN-HOST:PORT/v1
export UI_TARS_MODEL=ui-tars
export UI_TARS_API_KEY=local
```

## Interactive use

Open the repository in its devcontainer and select **Harness: Interactive
terminal** in VS Code, or run:

```bash
uv sync --group dev
uv run operator-harness repl --secrets-file secrets.json
```

The prompt waits for one command at a time, streams each measured stage, reports
terminal success only after visible verification, then returns to `operator>`.
Use `Ctrl+C` to cancel the current command and `exit` or `quit` to stop.

Other VS Code launch entries inspect local connection-file structure without
network access and run focused or full tests with the devcontainer interpreter.

## Development

```bash
uv run pytest
uv build
```

The devcontainer is Linux host-networked so local model services and NanoKVM
mDNS names remain reachable. Its initialization also supports linked Git
worktrees by mounting the shared Git directory.
