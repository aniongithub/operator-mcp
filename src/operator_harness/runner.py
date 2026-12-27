"""Measured observe/infer/act/verify command runners."""

from collections.abc import Callable, Iterable
from io import BytesIO
from pathlib import Path
import time

from PIL import Image, ImageChops, ImageStat, UnidentifiedImageError

from operator_harness.action_parser import parse_mobile_use_response
from operator_harness.config import ModelServiceConfig, NanoKvmConnectionConfig
from operator_harness.model import LocalUiTarsClient
from operator_harness.nanokvm import NanoKvmSession
from operator_harness.trace import TraceRecorder
from operator_harness.types import (
    DeviceAction,
    Frame,
    MobileActionName,
    ProgressEvent,
    ProgressStage,
    ProgressStatus,
)


class BenchmarkContaminationError(RuntimeError):
    pass


class ExperimentalAgentRunner:
    def __init__(
        self,
        connection: NanoKvmConnectionConfig,
        model: ModelServiceConfig,
        max_steps: int = 20,
        trace_directory: Path = Path(".operator-traces"),
        device_factory: Callable[[NanoKvmConnectionConfig], NanoKvmSession] = NanoKvmSession,
        model_factory: Callable[[ModelServiceConfig], LocalUiTarsClient] = LocalUiTarsClient,
        ensure_home_before_task: bool = False,
    ) -> None:
        self._connection_config = connection
        self._model_config = model
        self._max_steps = max_steps
        self._trace_directory = trace_directory
        self._device_factory = device_factory
        self._model_factory = model_factory
        self._ensure_home_before_task = ensure_home_before_task
        self._device: NanoKvmSession | None = None
        self._model: LocalUiTarsClient | None = None

    def run(self, command: str) -> Iterable[ProgressEvent]:
        if not command.strip():
            raise ValueError("command must not be empty")
        trace = TraceRecorder(self._trace_directory, command)
        try:
            yield from self._run(command, trace)
        except KeyboardInterrupt:
            event = ProgressEvent(
                ProgressStage.TERMINAL,
                ProgressStatus.CANCELLED,
                "Command cancelled; the NanoKVM session was closed.",
            )
            trace.event(event)
            self.close()
            yield event
        except BenchmarkContaminationError as error:
            self.close()
            event = ProgressEvent(
                ProgressStage.TERMINAL,
                ProgressStatus.INVALID,
                f"Benchmark invalidated: {error}",
            )
            trace.event(event)
            yield event
        except Exception as error:
            self.close()
            event = ProgressEvent(
                ProgressStage.TERMINAL,
                ProgressStatus.FAILED,
                f"Command failed ({type(error).__name__}: {error}).",
            )
            trace.event(event)
            yield event
        finally:
            trace.close()

    def close(self) -> None:
        if self._device is not None:
            self._device.close()
        if self._model is not None:
            self._model.close()
        self._device = None
        self._model = None

    def _run(self, command: str, trace: TraceRecorder) -> Iterable[ProgressEvent]:
        event = ProgressEvent(
            ProgressStage.RECEIVED,
            ProgressStatus.SUCCEEDED,
            (
                f"BENCHMARK ACTIVE - do not operate the phone. "
                f"Command accepted; trace {trace.trace_id}."
            ),
        )
        trace.event(event)
        yield event

        if self._device is None or self._model is None:
            started = time.perf_counter()
            yield self._start_event(
                ProgressStage.CONNECTION,
                "Establishing local NanoKVM and UI-TARS connections.",
                trace,
            )
            self._device = self._device_factory(self._connection_config)
            self._device.connect()
            self._model = self._model_factory(self._model_config)
            self._model.healthcheck()
            duration = (time.perf_counter() - started) * 1000
            event = self._timed_event(
                ProgressStage.CONNECTION,
                ProgressStatus.SUCCEEDED,
                "Connections established",
                duration,
            )
            trace.event(event, duration)
            yield event

        if self._ensure_home_before_task:
            yield from self._establish_home(self._device, self._model, trace)

        device = self._device
        model = self._model
        history: list[str] = []
        inference_instruction = command
        progress_made = False
        for step in range(1, self._max_steps + 1):
            frame, events = self._observe(
                device, trace, ProgressStage.OBSERVE, "Observed", step
            )
            yield from events

            started = time.perf_counter()
            yield self._start_event(
                ProgressStage.INFER,
                f"Step {step}: requesting UI-TARS action.",
                trace,
            )
            response = model.infer(inference_instruction, frame, tuple(history))
            trace.model_response(response, model.last_metrics)
            guard_frame = device.next_frame()
            if self._frame_change_score(frame, guard_frame) >= 8.0:
                trace.frame(guard_frame, "external-change")
                raise BenchmarkContaminationError(
                    f"phone changed during step {step} inference before any action"
                )
            duration = (time.perf_counter() - started) * 1000
            metric_suffix = ""
            if model.last_metrics is not None:
                metrics = model.last_metrics
                metric_suffix = (
                    f", TTFT {metrics.ttft_ms:.1f} ms"
                    if metrics.ttft_ms is not None
                    else ""
                )
                if metrics.tokens_per_second is not None:
                    metric_suffix += f", {metrics.tokens_per_second:.1f} tok/s"
            event = self._timed_event(
                ProgressStage.INFER,
                ProgressStatus.SUCCEEDED,
                f"Step {step}: inference completed{metric_suffix}",
                duration,
            )
            trace.event(event, duration)
            yield event

            started = time.perf_counter()
            yield self._start_event(
                ProgressStage.VALIDATE,
                f"Step {step}: validating action.",
                trace,
            )
            model_frame = model.phone_view(frame)
            parsed = parse_mobile_use_response(
                response,
                model_frame.size,
                model.config.coordinate_mode,
            )
            action = self._map_action_to_stream(parsed.action, model_frame)
            trace.action(action)
            duration = (time.perf_counter() - started) * 1000
            event = self._timed_event(
                ProgressStage.VALIDATE,
                ProgressStatus.SUCCEEDED,
                f"Step {step}: accepted {action.name.value}",
                duration,
            )
            trace.event(event, duration)
            yield event

            if action.name is MobileActionName.FINISHED:
                frame, events = self._observe(
                    device, trace, ProgressStage.REOBSERVE, "Re-observed", step
                )
                yield from events
                verified, events = self._verify(model, command, frame, trace, step)
                yield from events
                if verified:
                    yield self._terminal_success(trace, step)
                    return
                history.append("finished was not visibly verified")
                continue

            if (
                action.name is MobileActionName.PRESS_HOME
                and progress_made
                and model.would_regress_progress(
                    command, frame, "press_home", tuple(history)
                )
            ):
                event = ProgressEvent(
                    ProgressStage.VALIDATE,
                    ProgressStatus.FAILED,
                    (
                        f"Step {step}: rejected press_home because it would "
                        "discard visible task progress."
                    ),
                )
                trace.event(event)
                yield event
                history.append(
                    "press_home was rejected before HID because it would discard "
                    "visible task progress; continue within the current screen"
                )
                inference_instruction = command
                continue

            before_action_frame = frame
            action_started_at = time.time()
            started = time.perf_counter()
            yield self._start_event(
                ProgressStage.ACT,
                f"Step {step}: executing {action.name.value}.",
                trace,
            )
            self._execute_action(device, model, action)
            duration = (time.perf_counter() - started) * 1000
            event = self._timed_event(
                ProgressStage.ACT,
                ProgressStatus.SUCCEEDED,
                f"Step {step}: action executed",
                duration,
            )
            trace.event(event, duration)
            yield event

            started = time.perf_counter()
            yield self._start_event(
                ProgressStage.SETTLE,
                f"Step {step}: waiting for stream-visible change and stability.",
                trace,
            )
            frame, first_change_ms, stable_ms = device.post_action_frame(
                before_action_frame, action_started_at
            )
            trace.frame(frame, ProgressStage.REOBSERVE.value)
            duration = (time.perf_counter() - started) * 1000
            change_text = (
                f"first change {first_change_ms:.1f} ms"
                if first_change_ms is not None
                else "no visible change"
            )
            event = self._timed_event(
                ProgressStage.SETTLE,
                ProgressStatus.SUCCEEDED,
                f"Step {step}: {change_text}, stable frame {stable_ms:.1f} ms",
                duration,
            )
            trace.event(event, duration)
            yield event
            event = ProgressEvent(
                ProgressStage.REOBSERVE,
                ProgressStatus.SUCCEEDED,
                (
                    f"Step {step}: selected stream frame {frame.sequence}, "
                    f"age {(time.time() - frame.captured_at) * 1000:.1f} ms, "
                    f"motion {frame.motion_class}, dropped {frame.dropped_frames}."
                ),
            )
            trace.event(event)
            yield event
            verified, events = self._verify(model, command, frame, trace, step)
            yield from events
            changed = self._frame_changed(before_action_frame, frame)
            progress_made = progress_made or changed
            change_note = "screen changed" if changed else "no visible screen change"
            verification_note = "verifier saw possible completion" if verified else "not yet verified"
            history.append(
                f"step {step}: {action.name.value}; {change_note}; "
                f"{verification_note}; continue until the model emits finished and "
                "final verification passes"
            )
            inference_instruction = (
                command
                if changed
                else self._recovery_instruction(command, action.name)
            )

        event = ProgressEvent(
            ProgressStage.TERMINAL,
            ProgressStatus.FAILED,
            f"Task was not verified within {self._max_steps} steps.",
        )
        trace.event(event)
        yield event

    def _establish_home(self, device, model, trace):
        for attempt in range(1, 3):
            before = device.next_frame()
            started_at = time.time()
            device.press_home()
            frame, first_change_ms, stable_ms = device.post_action_frame(
                before, started_at
            )
            trace.frame(frame, "home-precondition")
            if model.is_home_screen(frame):
                event = ProgressEvent(
                    ProgressStage.OBSERVE,
                    ProgressStatus.SUCCEEDED,
                    (
                        f"Home precondition verified on attempt {attempt}; "
                        f"first change {first_change_ms} ms, "
                        f"stable {stable_ms:.1f} ms."
                    ),
                )
                trace.event(event)
                yield event
                return
            event = ProgressEvent(
                ProgressStage.OBSERVE,
                ProgressStatus.FAILED,
                f"Home precondition not visible after attempt {attempt}.",
            )
            trace.event(event)
            yield event
        raise RuntimeError("Home precondition could not be visibly verified")

    def _observe(self, device, trace, stage, verb, step):
        started = time.perf_counter()
        start_event = ProgressEvent(
            stage,
            ProgressStatus.STARTED,
            f"Step {step}: capturing frame.",
        )
        trace.event(start_event)
        frame = device.next_frame()
        trace.frame(frame, stage.value)
        duration = (time.perf_counter() - started) * 1000
        event = self._timed_event(
            stage,
            ProgressStatus.SUCCEEDED,
            f"Step {step}: {verb} {frame.size.width}x{frame.size.height} frame",
            duration,
        )
        trace.event(event, duration)
        return frame, (start_event, event)

    def _verify(self, model, command, frame, trace, step):
        started = time.perf_counter()
        start_event = ProgressEvent(
            ProgressStage.VERIFY,
            ProgressStatus.STARTED,
            f"Step {step}: verifying visible outcome.",
        )
        trace.event(start_event)
        verification = model.verify(command, frame)
        duration = (time.perf_counter() - started) * 1000
        status = (
            ProgressStatus.SUCCEEDED
            if verification.passed
            else ProgressStatus.FAILED
        )
        event = self._timed_event(
            ProgressStage.VERIFY,
            status,
            f"Step {step}: {verification.reason}",
            duration,
        )
        trace.event(event, duration)
        return verification.passed, (start_event, event)

    @staticmethod
    def _map_action_to_stream(action: DeviceAction, model_frame: Frame) -> DeviceAction:
        viewport = model_frame.viewport
        if viewport is None:
            return action
        arguments = dict(action.arguments)
        for name in ("point", "start_point", "end_point"):
            value = arguments.get(name)
            if value is not None:
                arguments[name] = viewport.map_to_source(value)
        return DeviceAction(action.name, arguments)

    @staticmethod
    def _recovery_instruction(task: str, action: MobileActionName) -> str:
        if action is MobileActionName.CLICK:
            recovery = (
                "The prior grounded click caused no visible screen change. "
                "Use press_back as the next recovery action; do not click again."
            )
        else:
            recovery = (
                f"The prior {action.value} action caused no visible screen change. "
                "Click a visible on-screen navigation control that exits or goes back. "
                "You MUST output click and must not repeat the prior action."
            )
        return f"{recovery}\nAfter recovery continue the original task: {task}"

    @staticmethod
    def _frame_changed(before, after) -> bool:
        return ExperimentalAgentRunner._frame_change_score(before, after) >= 1.0

    @staticmethod
    def _frame_change_score(before, after) -> float:
        try:
            with Image.open(BytesIO(before.data)).convert("RGB") as before_image:
                with Image.open(BytesIO(after.data)).convert("RGB") as after_image:
                    if before_image.size != after_image.size:
                        return 255.0
                    difference = ImageChops.difference(before_image, after_image)
                    mean = ImageStat.Stat(difference).mean
                    return sum(mean) / len(mean)
        except UnidentifiedImageError:
            return 255.0 if before.data != after.data else 0.0

    @staticmethod
    def _open_app_by_focus(
        device: NanoKvmSession,
        model: LocalUiTarsClient,
        app_name: str,
    ) -> None:
        device.press_home()
        time.sleep(1.0)
        target = app_name.casefold()
        for _ in range(16):
            device._tap_key(0x2B)
            time.sleep(0.5)
            frame = device.next_frame()
            focused = model.identify_focused_control(frame)
            if target in focused.casefold():
                device._tap_key(0x28)
                return
        raise RuntimeError(f"app was not found in visible keyboard focus: {app_name}")

    def _execute_action(
        self,
        device: NanoKvmSession,
        model: LocalUiTarsClient,
        action: DeviceAction,
    ) -> None:
        arguments = action.arguments
        if action.name is MobileActionName.CLICK:
            device.click(arguments["point"])
        elif action.name is MobileActionName.LONG_PRESS:
            device.long_press(arguments["point"])
        elif action.name is MobileActionName.TYPE:
            device.type_text(arguments["content"])
        elif action.name is MobileActionName.SCROLL:
            device.scroll(arguments["point"], arguments["direction"])
        elif action.name is MobileActionName.OPEN_APP:
            self._open_app_by_focus(device, model, arguments["app_name"])
        elif action.name is MobileActionName.DRAG:
            device.drag(arguments["start_point"], arguments["end_point"])
        elif action.name is MobileActionName.PRESS_HOME:
            device.press_home()
        elif action.name is MobileActionName.PRESS_BACK:
            device.press_back()
        else:
            raise ValueError("action cannot be executed")

    @staticmethod
    def _start_event(
        stage: ProgressStage,
        message: str,
        trace: TraceRecorder,
    ) -> ProgressEvent:
        event = ProgressEvent(stage, ProgressStatus.STARTED, message)
        trace.event(event)
        return event

    @staticmethod
    def _timed_event(stage, status, message, duration_ms):
        return ProgressEvent(stage, status, f"{message} ({duration_ms:.1f} ms).")

    @staticmethod
    def _terminal_success(trace: TraceRecorder, step: int) -> ProgressEvent:
        event = ProgressEvent(
            ProgressStage.TERMINAL,
            ProgressStatus.SUCCEEDED,
            f"Task visibly verified in {step} steps.",
        )
        trace.event(event)
        return event


class UnavailableCommandRunner:
    """Deterministic test runner for explicitly unavailable implementations."""

    def __init__(self, connection: NanoKvmConnectionConfig) -> None:
        self._connection = connection

    def run(self, command: str) -> Iterable[ProgressEvent]:
        if not command.strip():
            raise ValueError("command must not be empty")
        yield ProgressEvent(
            ProgressStage.RECEIVED,
            ProgressStatus.SUCCEEDED,
            "Command accepted.",
        )
        for stage, message in (
            (ProgressStage.CONNECTION, "NanoKVM connection is not implemented."),
            (ProgressStage.OBSERVE, "Frame acquisition is not implemented."),
            (ProgressStage.INFER, "UI-TARS inference is not implemented."),
            (ProgressStage.VALIDATE, "Action validation is not implemented."),
            (ProgressStage.ACT, "Device action execution is not implemented."),
            (ProgressStage.SETTLE, "UI settling is not implemented."),
            (ProgressStage.REOBSERVE, "Post-action observation is not implemented."),
            (ProgressStage.VERIFY, "Result verification is not implemented."),
        ):
            yield ProgressEvent(stage, ProgressStatus.UNAVAILABLE, message)
        yield ProgressEvent(
            ProgressStage.TERMINAL,
            ProgressStatus.FAILED,
            "Command cannot run until required implementations are configured.",
        )
