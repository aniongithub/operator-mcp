"""Local OpenAI-compatible UI-TARS MOBILE_USE client."""

from dataclasses import dataclass
from io import BytesIO
import json
import time

import httpx
from PIL import Image

from operator_harness.config import ModelServiceConfig
from operator_harness.types import Frame, PHONE_VIEWPORT


MOBILE_USE_PROMPT = """You are controlling a mobile device from screenshots.
Return exactly one next step using this format:
Thought: concise reasoning
Action: one action call

Allowed actions:
click(point='<point>x y</point>')
long_press(point='<point>x y</point>')
type(content='text')
scroll(point='<point>x y</point>', direction='up|down|left|right')
open_app(app_name='name')
drag(start_point='<point>x y</point>', end_point='<point>x y</point>')
press_home()
press_back()
finished(content='visible evidence that the task is complete')

Coordinates are integers from 0 to 1000. Choose actions dynamically from the
current screenshot. Never assume a task-specific workflow. The open_app action
is implemented through visible keyboard-focus navigation. When the current
screen is Home or an app launcher, you MUST use open_app(app_name='...') to
launch an app; do not click app icons. Use click for in-app controls. If the
history says an action caused no visible screen change, do not repeat that
action; choose a different visible navigation action such as press_back or a
grounded click. Use finished only when the final requested result is visibly
present in the screenshot.
"""


class ModelServiceError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Verification:
    passed: bool
    reason: str


@dataclass(frozen=True, slots=True)
class ModelMetrics:
    queue_ms: float | None
    prefill_ms: float | None
    ttft_ms: float | None
    decode_ms: float | None
    total_ms: float
    prompt_tokens: int | None
    output_tokens: int | None
    tokens_per_second: float | None
    server_e2e_ms: float | None


class LocalUiTarsClient:
    def __init__(self, config: ModelServiceConfig) -> None:
        self.config = config
        self.last_metrics: ModelMetrics | None = None
        self._client = httpx.Client(
            base_url=config.base_url.rstrip("/"),
            timeout=config.timeout_seconds,
            trust_env=False,
            headers={"Authorization": f"Bearer {config.api_key}"},
        )

    def close(self) -> None:
        self._client.close()

    @staticmethod
    def phone_view(frame: Frame) -> Frame:
        viewport = PHONE_VIEWPORT
        if frame.size != viewport.source_size:
            raise ModelServiceError(
                f"expected {viewport.source_size.width}x{viewport.source_size.height} stream"
            )
        with Image.open(BytesIO(frame.data)) as image:
            cropped = image.crop(
                (
                    viewport.left,
                    viewport.top,
                    viewport.left + viewport.size.width,
                    viewport.top + viewport.size.height,
                )
            )
            output = BytesIO()
            cropped.save(output, format="JPEG", quality=90)
        return Frame(
            data=output.getvalue(),
            size=viewport.size,
            media_type="image/jpeg",
            viewport=viewport,
        )

    def infer(self, task: str, frame: Frame, history: tuple[str, ...]) -> str:
        history_text = "\n".join(history[-8:]) or "(none)"
        prompt = (
            f"{MOBILE_USE_PROMPT}\nTask: {task}\n"
            f"Previous steps:\n{history_text}\nChoose the next action."
        )
        return self._complete(prompt, self.phone_view(frame), max_tokens=512)

    def verify(self, task: str, frame: Frame) -> Verification:
        prompt = (
            "Inspect only the current mobile screenshot and decide whether every "
            "requested outcome is visibly complete now. Mere availability of an app, "
            "icon, search control, or intermediate screen is not completion. For a "
            "search task, the final screenshot must visibly show the requested query "
            "and its result page. Respond with yes or no on the first line and concise "
            "visible evidence on the second line.\n"
            f"Task: {task}"
        )
        response = self._complete(prompt, self.phone_view(frame), max_tokens=160)
        lines = [line.strip() for line in response.splitlines() if line.strip()]
        if not lines:
            raise ModelServiceError("verification response has an invalid format")
        first = lines[0].lower()
        if first.startswith("verified:"):
            first = first.split(":", 1)[1].strip()
        value = first.rstrip(".:")
        if value not in {"yes", "no"}:
            raise ModelServiceError("verification response has an invalid result")
        if len(lines) < 2:
            return Verification(
                passed=False,
                reason="Verifier supplied no visible evidence.",
            )
        reason = lines[1].split(":", 1)[-1].strip()
        if not reason or reason.casefold() in {
            "no evidence supplied.",
            "no evidence supplied",
        }:
            return Verification(
                passed=False,
                reason="Verifier supplied no visible evidence.",
            )
        return Verification(passed=value == "yes", reason=reason)

    def would_regress_progress(
        self,
        task: str,
        frame: Frame,
        proposed_action: str,
        history: tuple[str, ...],
    ) -> bool:
        prompt = (
            "Decide whether the proposed action would discard visible progress "
            "toward the task. Respond exactly yes or no on the first line and a "
            "short reason on the second line.\n"
            f"Task: {task}\n"
            f"Proposed action: {proposed_action}\n"
            f"Recent progress: {'; '.join(history[-4:]) or '(none)'}"
        )
        response = self._complete(prompt, self.phone_view(frame), max_tokens=48)
        first = next(
            (line.strip().casefold() for line in response.splitlines() if line.strip()),
            "",
        )
        return first.rstrip(".:") == "yes"

    def identify_focused_control(self, frame: Frame) -> str:
        prompt = (
            "Identify the currently keyboard-focused app or control from the "
            "visible focus highlight. Reply with a short name only, or NONE if "
            "no focus is visible."
        )
        return self._complete(prompt, self.phone_view(frame), max_tokens=24).strip()

    def is_home_screen(self, frame: Frame) -> bool:
        prompt = (
            "Classify the current phone screen. Reply exactly HOME if this is the "
            "Android Home/launcher screen with app icons or widgets. Otherwise "
            "reply exactly OTHER. Do not include any other text."
        )
        response = self._complete(prompt, self.phone_view(frame), max_tokens=8)
        return response.strip().casefold().rstrip(".:") == "home"

    def healthcheck(self) -> None:
        try:
            response = self._client.get("/models")
            response.raise_for_status()
        except Exception as error:
            raise ModelServiceError(
                f"local UI-TARS service is unavailable ({type(error).__name__})"
            ) from None

    def _complete(self, prompt: str, frame: Frame, max_tokens: int) -> str:
        import base64

        image = base64.b64encode(frame.data).decode("ascii")
        payload = {
            "model": self.config.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{frame.media_type};base64,{image}"
                            },
                        },
                    ],
                }
            ],
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        before_metrics = self._server_metrics()
        started = time.perf_counter()
        first_token_at: float | None = None
        content_parts: list[str] = []
        prompt_tokens = None
        output_tokens = None
        try:
            with self._client.stream("POST", "/chat/completions", json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:]
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    usage = chunk.get("usage")
                    if usage:
                        prompt_tokens = usage.get("prompt_tokens")
                        output_tokens = usage.get("completion_tokens")
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    piece = choices[0].get("delta", {}).get("content")
                    if piece:
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        content_parts.append(piece)
            ended = time.perf_counter()
            content = "".join(content_parts).strip()
            if not content:
                raise ValueError("empty response")
            total_ms = (ended - started) * 1000
            ttft_ms = (
                (first_token_at - started) * 1000
                if first_token_at is not None
                else None
            )
            decode_ms = (
                (ended - first_token_at) * 1000
                if first_token_at is not None
                else None
            )
            tokens_per_second = (
                output_tokens / (decode_ms / 1000)
                if output_tokens is not None and decode_ms and decode_ms > 0
                else None
            )
            after_metrics = self._server_metrics()
            queue_ms = self._metric_delta(
                before_metrics, after_metrics, "vllm:request_queue_time_seconds"
            )
            prefill_ms = self._metric_delta(
                before_metrics, after_metrics, "vllm:request_prefill_time_seconds"
            )
            server_e2e_ms = self._metric_delta(
                before_metrics, after_metrics, "vllm:e2e_request_latency_seconds"
            )
            self.last_metrics = ModelMetrics(
                queue_ms=queue_ms,
                prefill_ms=prefill_ms,
                ttft_ms=ttft_ms,
                decode_ms=decode_ms,
                total_ms=total_ms,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                tokens_per_second=tokens_per_second,
                server_e2e_ms=server_e2e_ms,
            )
            return content
        except (KeyboardInterrupt, GeneratorExit):
            self.last_metrics = None
            raise
        except Exception as error:
            self.last_metrics = None
            raise ModelServiceError(
                f"local UI-TARS inference failed ({type(error).__name__})"
            ) from None

    def _server_metrics(self) -> dict[str, tuple[float, float]]:
        base = self.config.base_url.rsplit("/v1", 1)[0]
        try:
            response = self._client.get(f"{base}/metrics")
            response.raise_for_status()
        except Exception:
            return {}
        values: dict[str, dict[str, float]] = {}
        for line in response.text.splitlines():
            if line.startswith("#") or " " not in line:
                continue
            name_and_labels, raw_value = line.rsplit(" ", 1)
            name = name_and_labels.split("{", 1)[0]
            suffix = None
            if name.endswith("_sum"):
                name = name[:-4]
                suffix = "sum"
            elif name.endswith("_count"):
                name = name[:-6]
                suffix = "count"
            if suffix is None:
                continue
            try:
                value = float(raw_value)
            except ValueError:
                continue
            values.setdefault(name, {})[suffix] = value
        return {
            name: (parts["sum"], parts["count"])
            for name, parts in values.items()
            if "sum" in parts and "count" in parts
        }

    @staticmethod
    def _metric_delta(
        before: dict[str, tuple[float, float]],
        after: dict[str, tuple[float, float]],
        name: str,
    ) -> float | None:
        if name not in before or name not in after:
            return None
        sum_delta = after[name][0] - before[name][0]
        count_delta = after[name][1] - before[name][1]
        if count_delta <= 0:
            return None
        return sum_delta / count_delta * 1000
