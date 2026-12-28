"""Persistent terminal REPL."""

import asyncio
from collections.abc import Callable

from operator_harness.runner import HarnessRunner


async def run_repl(
    runner: HarnessRunner,
    *,
    read: Callable[[str], str] = input,
    write: Callable[[str], None] = print,
) -> int:
    write("Portal operator harness. Type exit or quit to stop.")
    while True:
        try:
            command = await asyncio.to_thread(read, "operator> ")
        except EOFError:
            return 0
        command = command.strip()
        if not command:
            continue
        if command.casefold() in {"exit", "quit"}:
            write("Stopped.")
            return 0
        try:
            result = await runner.run(command)
        except KeyboardInterrupt:
            write("Cancelled.")
            continue
        except Exception as error:
            write(f"Failed ({type(error).__name__}).")
            continue
        status = "succeeded" if result.success else "failed"
        detail = result.answer or result.verification_reason or "No result message."
        write(
            f"[{status}] {detail} steps={result.steps} trace={result.trace_path.name}"
        )
