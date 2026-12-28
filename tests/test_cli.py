from operator_harness.cli import build_parser


def test_cli_preserves_repl_and_provider_check_commands() -> None:
    parser = build_parser()

    assert parser.parse_args([]).command == "repl"
    assert parser.parse_args(["repl"]).command == "repl"
    assert parser.parse_args(["check"]).command == "check"
