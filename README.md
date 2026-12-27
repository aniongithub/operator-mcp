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
- A bounded compressed-frame ring with sequence, timestamps, age, hashes,
  motion classification, dropped-frame accounting, and stable-keyframe selection.
- Persistent WebSocket HID input using NanoKVM relative-mouse and keyboard reports.
- Frame-relative point calibration for click, long press, drag, and scroll.
- A local OpenAI-compatible UI-TARS `MOBILE_USE` client.
- Strict parsing of `click`, `long_press`, `type`, `scroll`, `open_app`, `drag`,
  `press_home`, `press_back`, and `finished`.
- An observe/infer/validate/act/settle/re-observe/verify loop.
- Post-action first-visible-change and stable-frame waits instead of fixed sleeps.
- Terminal progress events with per-stage latency measurements and cancellation.
- Sanitized JSONL traces in `.operator-traces/`; tasks, frames, model text, typed
  content, cookies, and credentials are represented only by hashes or metadata.

NanoKVM MCP is explicitly out of scope. Normal runs are vision-only: ADB is not
an observation, action, verification, or fallback path, and ADB-derived data
never enters model context or determines production success.

The devcontainer Compose project declares a one-shot `model-download` service
and a GPU-enabled NVIDIA vLLM `model` service for
`ByteDance-Seed/UI-TARS-1.5-7B`. Acquisition resumes into the host directory
`$HOME/.cache/huggingface`, verifies all seven LFS shard hashes, and writes a
host-persistent marker. Serving starts only after successful verification, mounts
the cache read-only, and runs with Hugging Face offline mode. Rebuilding the
container therefore does not redownload the checkpoint. The app reaches the
loopback-only service as `http://model:8000/v1`; public model URLs are rejected
so phone screenshots cannot be sent to a remote service.

Sanitized traces and runtime logs also persist on the host under the repository
bind mount (`.operator-traces/` and `.operator-vllm.log`) and are git-ignored.

Exactly one configurable model service owns the GPU. Select a record from
`.devcontainer/model-configs/`, then recreate `.devcontainer/model/devcontainer.json`:

```bash
python3 .devcontainer/switch-model-config.py ui-tars-1.5-7b-bf16-compiled
```

The approved 20-task library and staged model matrix are data in `benchmarks/`.
The full matrix remains gated until a configuration passes the five-task smoke.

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

The Compose model service uses served model name `ui-tars`. Another local or
private endpoint can be selected with `UI_TARS_BASE_URL`, `UI_TARS_MODEL`, and
`UI_TARS_API_KEY`.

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
network access, manually verify no-click cursor calibration, and run focused or
full tests with the devcontainer interpreter.

Manual cursor calibration uses measured stream-pixel-to-HID ratios and never
sends a button report:

```bash
uv run operator-harness cursor-calibrate --interactive
uv run operator-harness cursor-calibrate --x 0.5 --y 0.5 --pause-seconds 5
```

Defaults are independently configurable X/Y gains of 1.34 pixels per HID count
and 35 ms pacing between signed-127 reports. Each target prints phone-normalized
coordinates, mapped stream pixels, emitted HID counts, report count, and duration.

## Development

```bash
uv run pytest
uv build
```

The devcontainer initialization supports linked Git worktrees by mounting the
shared Git directory. `.devcontainer/model/devcontainer.json` targets the model
service independently for long image/model provisioning and readiness checks.
