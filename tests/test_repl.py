from io import StringIO

from operator_harness import (
    NanoKvmConnectionConfig,
    ProgressEvent,
    ProgressStage,
    ProgressStatus,
    UnavailableCommandRunner,
    run_repl,
)


class RecordingRunner:
    def __init__(self) -> None:
        self.commands: list[str] = []

    def run(self, command: str):
        self.commands.append(command)
        yield ProgressEvent(
            ProgressStage.RECEIVED,
            ProgressStatus.SUCCEEDED,
            "Command accepted.",
        )
        yield ProgressEvent(
            ProgressStage.TERMINAL,
            ProgressStatus.SUCCEEDED,
            "Command complete.",
        )


class FailingRunner:
    def run(self, command: str):
        raise RuntimeError("private-password")
        yield


def test_repl_waits_for_commands_streams_progress_and_returns_to_prompt() -> None:
    runner = RecordingRunner()
    output = StringIO()
    task = "open youtube and search for <foo>"

    result = run_repl(runner, StringIO(f"{task}\nexit\n"), output)

    assert result == 0
    assert runner.commands == [task]
    rendered = output.getvalue()
    assert "[received:succeeded] Command accepted." in rendered
    assert "[terminal:succeeded] Command complete." in rendered
    assert rendered.count("operator> ") == 2
    assert rendered.endswith("Stopped.\n")


def test_unavailable_runner_reports_each_unimplemented_stage_honestly() -> None:
    runner = UnavailableCommandRunner(NanoKvmConnectionConfig())

    events = tuple(runner.run("open youtube and search for <foo>"))

    assert tuple(event.stage for event in events) == tuple(ProgressStage)
    assert events[0].status is ProgressStatus.SUCCEEDED
    assert all(
        event.status is ProgressStatus.UNAVAILABLE for event in events[1:-1]
    )
    assert events[-1].status is ProgressStatus.FAILED


def test_repl_does_not_echo_runner_error_details() -> None:
    output = StringIO()

    result = run_repl(FailingRunner(), StringIO("run\nquit\n"), output)

    assert result == 0
    rendered = output.getvalue()
    assert "RuntimeError" in rendered
    assert "private-password" not in rendered
