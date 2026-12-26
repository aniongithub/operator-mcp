"""Command-line entrypoint for the experimental harness."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from operator_harness.config import (
    NanoKvmConnectionConfig,
    load_nanokvm_credentials,
)
from operator_harness.repl import run_repl
from operator_harness.runner import UnavailableCommandRunner


def add_secrets_file_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--secrets-file",
        type=Path,
        default=Path("secrets.json"),
        help="path to the local NanoKVM secrets JSON file",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="operator-harness")
    subparsers = parser.add_subparsers(dest="command")

    repl_parser = subparsers.add_parser(
        "repl",
        help="wait for natural-language commands in the terminal",
    )
    add_secrets_file_argument(repl_parser)

    inspect_parser = subparsers.add_parser(
        "inspect-connection",
        help="load local NanoKVM secrets without making a network connection",
    )
    add_secrets_file_argument(inspect_parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "inspect-connection":
        config = NanoKvmConnectionConfig(secrets_file=args.secrets_file)
        load_nanokvm_credentials(config.secrets_file)
        print("NanoKVM connection configuration loaded; no network connection was made.")
        return 0

    secrets_file = getattr(args, "secrets_file", Path("secrets.json"))
    config = NanoKvmConnectionConfig(secrets_file=secrets_file)
    return run_repl(UnavailableCommandRunner(config))
