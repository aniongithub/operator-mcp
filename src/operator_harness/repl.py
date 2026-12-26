"""Persistent terminal loop for one command at a time."""

from io import TextIOBase
import sys

from operator_harness.contracts import CommandRunner
from operator_harness.types import ProgressEvent, ProgressStage, ProgressStatus


PROMPT = "operator> "


def run_repl(
    runner: CommandRunner,
    input_stream: TextIOBase = sys.stdin,
    output_stream: TextIOBase = sys.stdout,
) -> int:
    output_stream.write("Experimental operator harness. Type exit or quit to stop.\n")

    try:
        while True:
            output_stream.write(PROMPT)
            output_stream.flush()
            line = input_stream.readline()
            if line == "":
                output_stream.write("\nStopped.\n")
                return 0

            command = line.strip()
            if not command:
                continue
            if command.casefold() in {"exit", "quit"}:
                output_stream.write("Stopped.\n")
                return 0

            try:
                for event in runner.run(command):
                    output_stream.write(f"{event.render()}\n")
                    output_stream.flush()
            except KeyboardInterrupt:
                event = ProgressEvent(
                    ProgressStage.TERMINAL,
                    ProgressStatus.CANCELLED,
                    "Command cancelled.",
                )
                output_stream.write(f"{event.render()}\n")
                output_stream.flush()
            except Exception as error:
                event = ProgressEvent(
                    ProgressStage.TERMINAL,
                    ProgressStatus.FAILED,
                    f"Runner failed with {type(error).__name__}.",
                )
                output_stream.write(f"{event.render()}\n")
                output_stream.flush()
    finally:
        close = getattr(runner, "close", None)
        if close is not None:
            close()
