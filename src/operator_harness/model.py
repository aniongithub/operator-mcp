"""Local OpenAI-compatible UI-TARS MOBILE_USE client."""

from dataclasses import dataclass

import httpx

from operator_harness.config import ModelServiceConfig
from operator_harness.types import Frame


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
history says an action
caused no visible screen change, do not repeat that action; choose a different
visible navigation action such as press_back or a grounded click. Use finished
only when the final requested result is visibly present in the screenshot.
"""


class ModelServiceError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Verification:
    passed: bool
    reason: str


class LocalUiTarsClient:
    def __init__(self, config: ModelServiceConfig) -> None:
        self.config = config
        self._client = httpx.Client(
            base_url=config.base_url.rstrip("/"),
            timeout=config.timeout_seconds,
            trust_env=False,
            headers={"Authorization": f"Bearer {config.api_key}"},
        )

    def close(self) -> None:
        self._client.close()

    def infer(self, task: str, frame: Frame, history: tuple[str, ...]) -> str:
        history_text = "\n".join(history[-8:]) or "(none)"
        prompt = (
            f"{MOBILE_USE_PROMPT}\nTask: {task}\n"
            f"Previous steps:\n{history_text}\nChoose the next action."
        )
        return self._complete(prompt, frame, max_tokens=512)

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
        response = self._complete(prompt, frame, max_tokens=160)
        lines = [line.strip() for line in response.splitlines() if line.strip()]
        if not lines:
            raise ModelServiceError("verification response has an invalid format")
        first = lines[0].lower()
        if first.startswith("verified:"):
            first = first.split(":", 1)[1].strip()
        value = first.rstrip(".:")
        if value not in {"yes", "no"}:
            raise ModelServiceError("verification response has an invalid result")
        reason = lines[1].split(":", 1)[-1].strip() if len(lines) > 1 else "No evidence supplied."
        return Verification(passed=value == "yes", reason=reason)

    def identify_focused_control(self, frame: Frame) -> str:
        prompt = (
            "Identify the currently keyboard-focused app or control from the "
            "visible focus highlight. Reply with a short name only, or NONE if "
            "no focus is visible."
        )
        return self._complete(prompt, frame, max_tokens=24).strip()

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
        }
        try:
            response = self._client.post("/chat/completions", json=payload)
            response.raise_for_status()
            body = response.json()
            content = body["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty response")
            return content.strip()
        except Exception as error:
            raise ModelServiceError(
                f"local UI-TARS inference failed ({type(error).__name__})"
            ) from None
