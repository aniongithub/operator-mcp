"""Explicit runner implementations for the experimental command boundary."""

from collections.abc import Iterable

from operator_harness.config import NanoKvmConnectionConfig
from operator_harness.types import ProgressEvent, ProgressStage, ProgressStatus


class UnavailableCommandRunner:
    """Report the unimplemented stages without pretending a command ran."""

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
        yield ProgressEvent(
            ProgressStage.CONNECTION,
            ProgressStatus.UNAVAILABLE,
            "NanoKVM connection transport is not implemented.",
        )
        yield ProgressEvent(
            ProgressStage.FRAME,
            ProgressStatus.UNAVAILABLE,
            "Frame acquisition is not implemented.",
        )
        yield ProgressEvent(
            ProgressStage.MODEL,
            ProgressStatus.UNAVAILABLE,
            "UI-TARS MOBILE_USE inference is not implemented.",
        )
        yield ProgressEvent(
            ProgressStage.DEVICE,
            ProgressStatus.UNAVAILABLE,
            "Device action execution is not implemented.",
        )
        yield ProgressEvent(
            ProgressStage.VERIFICATION,
            ProgressStatus.UNAVAILABLE,
            "Result verification is not implemented.",
        )
        yield ProgressEvent(
            ProgressStage.TERMINAL,
            ProgressStatus.FAILED,
            "Command cannot run until required implementations are configured.",
        )
