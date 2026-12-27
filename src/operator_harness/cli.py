"""Command-line entrypoint for the experimental harness."""

import argparse
from collections.abc import Sequence
from pathlib import Path
import time

from operator_harness.config import (
    ModelServiceConfig,
    NanoKvmConnectionConfig,
    load_nanokvm_credentials,
)
from operator_harness.repl import run_repl
from operator_harness.runner import ExperimentalAgentRunner
from operator_harness.nanokvm import NanoKvmSession
from operator_harness.types import PHONE_VIEWPORT, Point


CURSOR_TARGETS = {
    "center": Point(0.5, 0.5),
    "top-left": Point(0.1, 0.1),
    "top-right": Point(0.9, 0.1),
    "bottom-left": Point(0.1, 0.9),
    "bottom-right": Point(0.9, 0.9),
    "top-mid": Point(0.5, 0.1),
    "right-mid": Point(0.9, 0.5),
    "bottom-mid": Point(0.5, 0.9),
    "left-mid": Point(0.1, 0.5),
}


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
    repl_parser.add_argument("--max-steps", type=int, default=20)
    repl_parser.add_argument(
        "--trace-directory",
        type=Path,
        default=Path(".operator-traces"),
    )

    inspect_parser = subparsers.add_parser(
        "inspect-connection",
        help="load local NanoKVM secrets without making a network connection",
    )
    add_secrets_file_argument(inspect_parser)
    cursor_parser = subparsers.add_parser(
        "cursor-calibrate",
        help="move the visible cursor to phone-viewport targets without clicking",
    )
    add_secrets_file_argument(cursor_parser)
    cursor_parser.add_argument(
        "--target",
        action="append",
        choices=tuple(CURSOR_TARGETS),
        help="named target; repeat for a custom sequence",
    )
    cursor_parser.add_argument("--x", type=float)
    cursor_parser.add_argument("--y", type=float)
    cursor_parser.add_argument("--pause-seconds", type=float, default=2.0)
    cursor_parser.add_argument("--interactive", action="store_true")
    cursor_parser.add_argument("--pixels-per-count-x", type=float, default=1.34)
    cursor_parser.add_argument("--pixels-per-count-y", type=float, default=1.34)
    cursor_parser.add_argument("--report-interval-ms", type=float, default=35.0)
    return parser


def run_cursor_calibration(args) -> int:
    if (args.x is None) != (args.y is None):
        raise ValueError("--x and --y must be supplied together")
    if args.x is not None:
        if not 0 <= args.x <= 1 or not 0 <= args.y <= 1:
            raise ValueError("--x and --y must be normalized within 0..1")
        targets = [(f"custom({args.x:.3f},{args.y:.3f})", Point(args.x, args.y))]
    elif args.target:
        targets = [(name, CURSOR_TARGETS[name]) for name in args.target]
    else:
        order = (
            "center",
            "top-left",
            "top-right",
            "bottom-right",
            "bottom-left",
            "top-mid",
            "right-mid",
            "bottom-mid",
            "left-mid",
        )
        targets = [(name, CURSOR_TARGETS[name]) for name in order]

    session = NanoKvmSession(
        NanoKvmConnectionConfig(
            secrets_file=args.secrets_file,
            pointer_pixels_per_count_x=args.pixels_per_count_x,
            pointer_pixels_per_count_y=args.pixels_per_count_y,
            pointer_report_interval_seconds=args.report_interval_ms / 1000,
        )
    )
    try:
        session.connect()
        frame = session.next_frame()
        print(
            "Cursor calibration active: movement only, no button reports. "
            f"stream={frame.size.width}x{frame.size.height}"
        )
        for name, phone_point in targets:
            stream_point = PHONE_VIEWPORT.map_to_source(phone_point)
            result = session.move_cursor(stream_point)
            print(
                f"target={name} phone=({phone_point.x:.3f},{phone_point.y:.3f}) "
                f"crop_px=({round(phone_point.x * 485)},"
                f"{round(phone_point.y * 1079)}) "
                f"stream_px=({result.stream_pixel_x},{result.stream_pixel_y}) "
                f"hid_counts=({result.hid_count_x},{result.hid_count_y}) "
                f"pixels_per_count=({result.pixels_per_count_x:.3f},"
                f"{result.pixels_per_count_y:.3f}) reports={result.reports} "
                f"duration_ms={result.duration_ms:.1f}",
                flush=True,
            )
            if args.interactive:
                input("Observe the cursor, then press Enter for the next target...")
            elif args.pause_seconds:
                time.sleep(args.pause_seconds)
    finally:
        session.close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "inspect-connection":
        config = NanoKvmConnectionConfig(secrets_file=args.secrets_file)
        load_nanokvm_credentials(config.secrets_file)
        print("NanoKVM connection configuration loaded; no network connection was made.")
        return 0
    if args.command == "cursor-calibrate":
        return run_cursor_calibration(args)

    secrets_file = getattr(args, "secrets_file", Path("secrets.json"))
    max_steps = getattr(args, "max_steps", 20)
    trace_directory = getattr(args, "trace_directory", Path(".operator-traces"))
    runner = ExperimentalAgentRunner(
        connection=NanoKvmConnectionConfig(secrets_file=secrets_file),
        model=ModelServiceConfig.from_environment(),
        max_steps=max_steps,
        trace_directory=trace_directory,
        ensure_home_before_task=True,
    )
    return run_repl(runner)
