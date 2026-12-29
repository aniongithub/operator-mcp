# Portal operator harness

A small experimental mobile-agent harness built on maintained Mobilerun seams:

- **Device:** one physical Android phone over USB/ADB with the hardened Mobilerun Portal required.
- **Observation/action:** fused accessibility tree + screenshot through `mobilerun-core`; semantic element actions with coordinate fallback.
- **Agent workflow:** `mobilerun-agents` selection, response repair, unchanged/repeated/cycle guards, and bounded execution.
- **Model:** any user-configured OpenAI-compatible `/v1` endpoint supporting multimodal chat completions and native function/tool calls.

There is no NanoKVM transport, HID calibration, bundled model server, model downloader, checkpoint lifecycle, or provider-specific action dialect.

## Development container

All development and validation runs inside the devcontainer. The repository is bind-mounted from the host, so source and traces survive rebuilds. The container includes ADB but does not start or manage a model server.

```bash
# Open in the devcontainer, then:
uv sync --all-groups
cp .env.example .env
```

## Phone setup

1. Connect exactly one physical Android phone over USB.
2. Enable USB debugging and authorize the container's persisted ADB key.
3. Install and harden Mobilerun Portal (`com.mobilerun.portal`).
4. Enable its accessibility service and IME. The harness requires Portal and does not fall back to raw ADB screenshots or coordinate-only automation.

The devcontainer bind-mounts `/dev/bus/usb`, grants only USB character devices (`c 189:* rmw`), and adds host supplementary group GID `46`. On this host, GID 46 is `plugdev` and the Pixel USB node is group-readable/writable. If another host uses a different group for `/dev/bus/usb`, update `group_add` to that host GID; do not use privileged mode. Mounting the USB bus directory, rather than one device node, keeps reconnects and post-reboot device-number changes visible.

Set `OPERATOR_ADB_SERIAL` only when more than one authorized USB device is attached.

## OpenAI-compatible endpoint

Configure `.env` or equivalent environment variables:

```bash
OPERATOR_OPENAI_BASE_URL=http://127.0.0.1:1234/v1
OPERATOR_OPENAI_MODEL=your-loaded-model-id
OPERATOR_OPENAI_API_KEY=
OPERATOR_OPENAI_HEADERS={}
```

The base URL may be local, private, or public. The harness validates `/v1/models`, verifies the configured model ID, sends screenshot + structured Portal state, and requires native tool calls. Streaming is used when supported and falls back to non-streaming tool calls when necessary. Unsupported multimodal/tool behavior fails explicitly.

LM Studio works when its OpenAI-compatible server is enabled and the loaded model supports image input and tool calls. The harness never starts, stops, or downloads models.

## Run

```bash
uv run operator-harness check
uv run operator-harness repl
```

The REPL keeps the Portal device and provider connection open across tasks. Each task begins from an ADB-verified Home workspace. The dedicated clean-device experiment defaults to `OPERATOR_APPROVAL_POLICY=allow_all`: Mobilerun is a pure executor and every gated action is approved, including indexed taps and consequential operations. The model prompt still classifies popups, onboarding, resumed prior content, authentication, permissions, consent, and consequential effects for telemetry and recovery, but does not block or prompt. Ctrl-C is the emergency stop. Embedders can inject a stricter async approval callable later without changing device or agent orchestration.

## Local diagnostic traces

The clean-device experiment defaults to `OPERATOR_TRACE_MODE=full`. Every task
gets a repository-local, gitignored directory under `.operator-traces/` with:

- full OpenAI-compatible request payloads and response metadata;
- every raw SSE chunk plus the losslessly reconstructed content, reasoning and
  native tool call;
- stable provider call IDs shared by requests, responses, selector parsing,
  verifier parsing and errors;
- complete task, structured Portal screen text, candidate and selected tool
  names/arguments, Mobilerun action/result trajectory, final observation and
  screenshots/evidence;
- provider timing/token telemetry and task outcome context.

These files are intentionally diagnostic and may contain everything visible or
typed on the dedicated phone. They remain gitignored and are not part of normal
published artifacts. Set `OPERATOR_TRACE_MODE=sanitized` for the retained
compact production-oriented summary: hashes, counts, selected-option indices,
timing/token metrics and one evidence image without task/model/tree content.
API keys and custom authentication headers are not written in either mode.
`DO_NOT_TRACK=1` remains enforced before Mobilerun imports so its optional
PostHog telemetry cannot receive task goals.

The maintained 20-task read-only library is `benchmarks/mobile_tasks.json`.

## Validation

```bash
uv run pytest
uv run ruff check .
uv run mypy
```
