from pathlib import Path

import pytest

from operator_harness.repl import run_repl
from operator_harness.runner import RunResult


@pytest.mark.asyncio
async def test_repl_keeps_runner_alive_for_multiple_tasks() -> None:
    class Runner:
        def __init__(self) -> None:
            self.tasks = []

        async def run(self, task):
            self.tasks.append(task)
            return RunResult(True, "done", 1, "visible", Path("trace.json"))

    runner = Runner()
    commands = iter(("first", "second", "exit"))
    output = []

    result = await run_repl(
        runner,
        read=lambda prompt: next(commands),
        write=output.append,
    )

    assert result == 0
    assert runner.tasks == ["first", "second"]
    assert output[-1] == "Stopped."
