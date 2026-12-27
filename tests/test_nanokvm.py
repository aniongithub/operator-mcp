from base64 import b64decode
import hashlib
from urllib.parse import unquote

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

from operator_harness import (
    NanoKvmConnectionConfig,
    NanoKvmSession,
    Point,
    Size,
    Viewport,
)


class FakeWebSocket:
    def __init__(self) -> None:
        self.reports: list[bytes] = []

    def send_binary(self, report: bytes) -> None:
        self.reports.append(report)


def session_with_pointer(
    *, x_gain: float = 1.34, y_gain: float = 1.34, interval: float = 0
):
    session = NanoKvmSession(
        NanoKvmConnectionConfig(
            pointer_pixels_per_count_x=x_gain,
            pointer_pixels_per_count_y=y_gain,
            pointer_report_interval_seconds=interval,
        )
    )
    socket = FakeWebSocket()
    session._ws = socket
    session._frame_size = Size(width=1920, height=1080)
    return session, socket


def test_password_encoding_matches_nanokvm_openssl_format() -> None:
    encoded = NanoKvmSession._encrypt_password("private-password")
    payload = b64decode(unquote(encoded))
    assert payload.startswith(b"Salted__")
    salt = payload[8:16]
    encrypted = payload[16:]
    key_iv = b""
    previous = b""
    while len(key_iv) < 48:
        previous = hashlib.md5(previous + b"nanokvm-sipeed-2024" + salt).digest()
        key_iv += previous
    cipher = AES.new(key_iv[:32], AES.MODE_CBC, key_iv[32:48])

    assert unpad(cipher.decrypt(encrypted), AES.block_size) == b"private-password"


def test_press_home_uses_bottom_left_relative_hot_corner() -> None:
    session, socket = session_with_pointer(interval=0.035)
    sleeps = []
    session._sleep = sleeps.append

    session.press_home()

    assert len(socket.reports) == 36
    assert socket.reports[:6] == [bytes((2, 0, 127, 129, 0))] * 6
    assert socket.reports[6:] == [bytes((2, 0, 129, 127, 0))] * 30
    assert session._cursor_pixel is None
    assert sleeps.count(0.035) == 36


def test_crop_to_stream_to_hid_conversion() -> None:
    viewport = Viewport(717, 0, Size(486, 1080), Size(1920, 1080))
    stream_point = viewport.map_to_source(Point(0.5, 0.5))
    session, _ = session_with_pointer()

    result = session.move_cursor(stream_point)

    assert (result.stream_pixel_x, result.stream_pixel_y) == (960, 540)
    assert (result.hid_count_x, result.hid_count_y) == (181, 403)
    assert session._cursor_pixel == (960, 540)


def test_anisotropic_calibration_and_negative_deltas() -> None:
    session, socket = session_with_pointer(x_gain=2.0, y_gain=4.0)

    assert session._pixel_delta_to_hid_counts(200, 200) == (100, 50)
    reports = session._move_pixels(-260, 260)

    assert reports == 2
    assert socket.reports == [
        bytes((2, 0, 129, 65, 0)),
        bytes((2, 0, 253, 0, 0)),
    ]


def test_report_chunking_and_pacing() -> None:
    session, socket = session_with_pointer(interval=0.035)
    sleeps = []
    session._sleep = sleeps.append

    reports = session._move_counts(300, -260)

    assert reports == 3
    assert socket.reports == [
        bytes((2, 0, 127, 129, 0)),
        bytes((2, 0, 127, 129, 0)),
        bytes((2, 0, 46, 250, 0)),
    ]
    assert sleeps == [0.035, 0.035, 0.035]


def test_drag_uses_same_calibrated_pixel_transform() -> None:
    session, socket = session_with_pointer(x_gain=2.0, y_gain=4.0)
    session._sleep = lambda _: None
    session._cursor_pixel = (100, 100)

    session._move_pixels(200, -200, buttons=1)

    assert socket.reports == [bytes((2, 1, 100, 206, 0))]
    assert session._cursor_pixel == (300, -100)


def test_relative_pointer_calibrates_then_clicks() -> None:
    session, socket = session_with_pointer(interval=0)
    session._sleep = lambda _: None

    session.click(Point(0.5, 0.25), hold_seconds=0)

    assert socket.reports
    assert all(len(report) == 5 and report[0] == 2 for report in socket.reports)
    assert socket.reports[-2][1] == 1
    assert socket.reports[-1][1] == 0
