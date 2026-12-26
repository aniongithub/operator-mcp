from base64 import b64decode
import hashlib
from urllib.parse import unquote

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

from operator_harness import NanoKvmConnectionConfig, NanoKvmSession, Point, Size


class FakeWebSocket:
    def __init__(self) -> None:
        self.reports: list[bytes] = []

    def send_binary(self, report: bytes) -> None:
        self.reports.append(report)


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
    session = NanoKvmSession(NanoKvmConnectionConfig())
    socket = FakeWebSocket()
    session._ws = socket

    session.press_home()

    assert len(socket.reports) == 36
    assert socket.reports[:6] == [bytes((2, 0, 127, 129, 0))] * 6
    assert socket.reports[6:] == [bytes((2, 0, 129, 127, 0))] * 30


def test_relative_pointer_calibrates_then_clicks() -> None:
    session = NanoKvmSession(NanoKvmConnectionConfig())
    socket = FakeWebSocket()
    session._ws = socket
    session._frame_size = Size(width=400, height=800)

    session.click(Point(0.5, 0.25), hold_seconds=0)

    assert socket.reports
    assert all(len(report) == 5 and report[0] == 2 for report in socket.reports)
    assert socket.reports[0][2:4] == bytes((129, 129))
    assert socket.reports[-2][1] == 1
    assert socket.reports[-1][1] == 0
