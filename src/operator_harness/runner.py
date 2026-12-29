"""Mobilerun-backed task execution."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from mobilerun.core.screen import ScreenProvider
from mobilerun_agents import AgentOperator
from mobilerun_agents.agent.action_selector.decision_model import DecisionSelector

from operator_harness.approval import ApprovalPolicy, allow_all_policy
from operator_harness.config import HarnessConfig
from operator_harness.device import PortalDeviceSession
from operator_harness.provider import OpenAICompatibleDecisionModel
from operator_harness.trace import TraceSession, TraceWriter


@dataclass(frozen=True, slots=True)
class RunResult:
    success: bool
    answer: str | None
    steps: int | None
    verification_reason: str
    trace_path: Path


class HarnessRunner:
    def __init__(
        self,
        config: HarnessConfig,
        *,
        approval_policy: ApprovalPolicy | None = None,
    ) -> None:
        self.config = config
        self.provider = OpenAICompatibleDecisionModel(config.provider)
        self.approval_policy = approval_policy or allow_all_policy()
        self._session = PortalDeviceSession(
            config.device,
            hitl_gate=self.approval_policy,
        )
        self._operator: AgentOperator | None = None

    async def __aenter__(self) -> "HarnessRunner":
        await self.provider.validate()
        await self._session.__aenter__()
        selector = DecisionSelector(self.provider, vision="on")
        sanitize = self.config.trace_mode == "sanitized"
        self._operator = AgentOperator(
            selector=selector,
            record=True,
            full_evidence=True,
            mask_screens=sanitize,
            mask_recordings=sanitize,
        )
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self._session.__aexit__(*exc_info)
        await self.provider.aclose()
        self._operator = None

    async def run(
        self,
        task: str,
        *,
        max_steps: int | None = None,
        timeout_seconds: float | None = None,
    ) -> RunResult:
        if not task.strip():
            raise ValueError("task must not be empty")
        if self._operator is None or self._session.device is None:
            raise RuntimeError("runner is not connected")
        started = time.perf_counter()
        full_trace = (
            TraceSession(self.config.trace_directory, "full", task)
            if self.config.trace_mode == "full"
            else None
        )
        self.provider.set_trace(full_trace)
        metric_start = len(self.provider.metrics_history)
        decision_start = len(self.provider.decision_history)
        try:
            starting_state = await self._session.reset_home()
            if full_trace is not None:
                full_trace.record("device.starting_state", state=starting_state)
            execution = await self._operator.do(
                self._session.device,
                task,
                max_steps=max_steps or self.config.max_steps,
                timeout=(
                    (timeout_seconds or self.config.provider.timeout_seconds)
                    * self.config.provider.timeout_multiplier
                ),
            )
            if full_trace is not None:
                full_trace.record(
                    "agent.execution",
                    success=execution.success,
                    answer=execution.answer,
                    output=execution.output,
                    steps=execution.steps,
                    task_id=execution.task_id,
                    trajectory_path=execution.trajectory_path,
                    copied_trajectory=full_trace.copy_trajectory(
                        execution.trajectory_path
                    ),
                )
            mask = self.config.trace_mode == "sanitized"
            screen = await ScreenProvider(self._session.device, mask=mask).observe(
                screenshot=True
            )
            if full_trace is not None:
                full_trace.record(
                    "device.final_observation",
                    ui=screen.ui,
                    fingerprint=screen.fingerprint,
                    screenshot=full_trace.write_evidence(
                        "final-observation.png", screen.screenshot
                    ),
                )
            verification = await self.provider.verify_visible(
                task,
                screen.ui.formatted_text,
                screen.screenshot,
            )
            state = self._session.oracle.state()
            success = execution.success and verification.passed
            if full_trace is not None:
                path = full_trace.finish(
                    success=success,
                    steps=execution.steps,
                    answer=execution.answer,
                    verification=verification,
                    final_state=state,
                    decisions=self.provider.decision_history[decision_start:],
                    provider_metrics=self.provider.metrics_history[metric_start:],
                    timeout_multiplier=self.config.provider.timeout_multiplier,
                )
            else:
                path = TraceWriter(self.config.trace_directory).write(
                    task=task,
                    success=success,
                    steps=execution.steps,
                    started_at=started,
                    timeout_multiplier=self.config.provider.timeout_multiplier,
                    answer=execution.answer,
                    verification_passed=verification.passed,
                    verification_reason=verification.reason,
                    final_package=state.resumed_package,
                    trajectory_path=execution.trajectory_path,
                    evidence=screen.screenshot,
                    decisions=tuple(self.provider.decision_history[decision_start:]),
                    metrics=tuple(self.provider.metrics_history[metric_start:]),
                )
            return RunResult(
                success=success,
                answer=execution.answer,
                steps=execution.steps,
                verification_reason=verification.reason,
                trace_path=path,
            )
        except BaseException as error:
            if full_trace is not None:
                full_trace.record(
                    "task.error",
                    error_type=type(error).__name__,
                    error_message=str(error),
                )
                full_trace.finish(success=False, error_type=type(error).__name__)
            raise
        finally:
            self.provider.set_trace(None)
            await self._session.reset_home()
