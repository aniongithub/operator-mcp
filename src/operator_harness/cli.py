"""Command-line entrypoint."""

import argparse
import asyncio
from collections.abc import Sequence

from operator_harness.config import HarnessConfig
from operator_harness.provider import OpenAICompatibleDecisionModel
from operator_harness.repl import run_repl
from operator_harness.runner import HarnessRunner


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="operator-harness")
    parser.add_argument(
        "command",
        nargs="?",
        choices=("repl", "check"),
        default="repl",
    )
    return parser


async def _main(args: argparse.Namespace) -> int:
    config = HarnessConfig.from_environment()
    if args.command == "check":
        provider = OpenAICompatibleDecisionModel(config.provider)
        try:
            model = await provider.validate()
        finally:
            await provider.aclose()
        print(f"OpenAI-compatible provider ready: {model}")
        return 0
    async with HarnessRunner(config) as runner:
        return await run_repl(runner)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return asyncio.run(_main(args))
