from pathlib import Path

from operator_harness import Frame, Point, Size
from operator_harness.cli import main
from operator_harness.nanokvm import PointerMoveResult


def test_inspect_connection_emits_no_loaded_values(
    tmp_path: Path, capsys
) -> None:
    secrets_file = tmp_path / "secrets.json"
    secrets_file.write_text(
        '{"hostname": "private-host", "username": "private-user", '
        '"password": "private-password"}',
        encoding="utf-8",
    )

    result = main(["inspect-connection", "--secrets-file", str(secrets_file)])
    output = capsys.readouterr().out

    assert result == 0
    assert "no network connection was made" in output
    assert "private-host" not in output
    assert "private-user" not in output
    assert "private-password" not in output


def test_cursor_calibration_emits_geometry_without_clicking(
    monkeypatch, capsys
) -> None:
    class FakeSession:
        def __init__(self, config) -> None:
            self.config = config

        def connect(self) -> None:
            pass

        def close(self) -> None:
            pass

        def next_frame(self) -> Frame:
            return Frame(b"frame", Size(1920, 1080), "image/jpeg")

        def move_cursor(self, point: Point) -> PointerMoveResult:
            return PointerMoveResult(
                requested_point=point,
                stream_pixel_x=960,
                stream_pixel_y=540,
                hid_count_x=716,
                hid_count_y=403,
                reports=19,
                duration_ms=665.0,
                pixels_per_count_x=self.config.pointer_pixels_per_count_x,
                pixels_per_count_y=self.config.pointer_pixels_per_count_y,
            )

    monkeypatch.setattr("operator_harness.cli.NanoKvmSession", FakeSession)

    result = main(
        [
            "cursor-calibrate",
            "--target",
            "center",
            "--pause-seconds",
            "0",
        ]
    )
    output = capsys.readouterr().out

    assert result == 0
    assert "movement only, no button reports" in output
    assert "target=center" in output
    assert "stream_px=(960,540)" in output
    assert "hid_counts=(716,403)" in output
    assert "pixels_per_count=(1.340,1.340)" in output
