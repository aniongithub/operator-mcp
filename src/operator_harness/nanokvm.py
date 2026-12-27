"""Direct NanoKVM HTTP, MJPEG, and HID WebSocket transport."""

from base64 import b64encode
from collections import deque
from dataclasses import dataclass
from io import BytesIO
import hashlib
import os
import socket
import struct
import threading
import time
from urllib.parse import quote, urlparse, urlunparse

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import httpx
from PIL import Image
import websocket

from operator_harness.config import (
    NanoKvmConnectionConfig,
    load_nanokvm_credentials,
)
from operator_harness.types import Frame, Point, Size


class NanoKvmError(RuntimeError):
    """A secret-safe NanoKVM connection or transport failure."""


@dataclass(frozen=True, slots=True)
class FrameSnapshot:
    frame: Frame
    sequence: int
    captured_at: float
    thumbnail: bytes


@dataclass(frozen=True, slots=True)
class PointerMoveResult:
    requested_point: Point
    stream_pixel_x: int
    stream_pixel_y: int
    hid_count_x: int
    hid_count_y: int
    reports: int
    duration_ms: float
    pixels_per_count_x: float
    pixels_per_count_y: float


class LatestMjpegStream:
    def __init__(self, client: httpx.Client, timeout_seconds: float) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds
        self._condition = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._frames: deque[FrameSnapshot] = deque(maxlen=32)
        self._dropped_frames = 0
        self._error: str | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="nanokvm-mjpeg", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def next_frame(self, after_sequence: int = -1) -> FrameSnapshot:
        deadline = time.monotonic() + self._timeout_seconds
        with self._condition:
            while not self._stop.is_set():
                if self._frames and self._frames[-1].sequence > after_sequence:
                    return self._frames[-1]
                if self._error is not None:
                    raise NanoKvmError(self._error)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise NanoKvmError("timed out waiting for a NanoKVM frame")
                self._condition.wait(remaining)
        raise NanoKvmError("NanoKVM frame stream stopped")

    def newest_stable_frame(
        self, after_sequence: int = -1, stable_frames: int = 2
    ) -> FrameSnapshot:
        deadline = time.monotonic() + self._timeout_seconds
        with self._condition:
            while not self._stop.is_set():
                candidates = [
                    frame for frame in self._frames if frame.sequence > after_sequence
                ]
                if len(candidates) >= stable_frames:
                    tail = candidates[-stable_frames:]
                    if all(
                        item.frame.motion_class == "stable" for item in tail[1:]
                    ):
                        return tail[-1]
                if self._error is not None:
                    raise NanoKvmError(self._error)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if candidates:
                        return candidates[-1]
                    raise NanoKvmError("timed out waiting for a stable NanoKVM frame")
                self._condition.wait(remaining)
        raise NanoKvmError("NanoKVM frame stream stopped")

    def post_action_frame(
        self,
        after_sequence: int,
        action_started_at: float,
        change_threshold: float = 2.0,
    ) -> tuple[FrameSnapshot, float | None, float]:
        first_change_ms = None
        deadline = time.monotonic() + self._timeout_seconds
        last_sequence = after_sequence
        stable_count = 0
        with self._condition:
            while not self._stop.is_set():
                candidates = [
                    frame for frame in self._frames if frame.sequence > last_sequence
                ]
                for candidate in candidates:
                    last_sequence = candidate.sequence
                    if candidate.captured_at < action_started_at:
                        continue
                    if (
                        first_change_ms is None
                        and (candidate.frame.motion_score or 0) >= change_threshold
                    ):
                        first_change_ms = (
                            candidate.captured_at - action_started_at
                        ) * 1000
                    if first_change_ms is not None:
                        if candidate.frame.motion_class == "stable":
                            stable_count += 1
                            if stable_count >= 2:
                                return (
                                    candidate,
                                    first_change_ms,
                                    (candidate.captured_at - action_started_at)
                                    * 1000,
                                )
                        else:
                            stable_count = 0
                if self._error is not None:
                    raise NanoKvmError(self._error)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    latest = self._frames[-1] if self._frames else None
                    if latest is None:
                        raise NanoKvmError("no post-action NanoKVM frame")
                    return (
                        latest,
                        first_change_ms,
                        max(0.0, (latest.captured_at - action_started_at) * 1000),
                    )
                self._condition.wait(remaining)
        raise NanoKvmError("NanoKVM frame stream stopped")

    def _run(self) -> None:
        try:
            with self._client.stream("GET", "/api/stream/mjpeg") as response:
                response.raise_for_status()
                buffer = bytearray()
                sequence = 0
                for chunk in response.iter_bytes():
                    if self._stop.is_set():
                        return
                    buffer.extend(chunk)
                    while True:
                        start = buffer.find(b"\xff\xd8")
                        if start < 0:
                            if len(buffer) > 1024 * 1024:
                                del buffer[:-2]
                            break
                        end = buffer.find(b"\xff\xd9", start + 2)
                        if end < 0:
                            if start > 0:
                                del buffer[:start]
                            break
                        jpeg = bytes(buffer[start : end + 2])
                        del buffer[: end + 2]
                        with Image.open(BytesIO(jpeg)) as image:
                            size = Size(width=image.width, height=image.height)
                            phone = image.crop((717, 0, 1203, 1080))
                            phone.thumbnail((54, 120))
                            thumbnail = phone.convert("L").tobytes()
                        previous = self._frames[-1] if self._frames else None
                        motion_score = (
                            self._motion_score(previous.thumbnail, thumbnail)
                            if previous is not None
                            else 0.0
                        )
                        sequence += 1
                        captured_at = time.time()
                        frame = Frame(
                            data=jpeg,
                            size=size,
                            media_type="image/jpeg",
                            sequence=sequence,
                            captured_at=captured_at,
                            content_hash=hashlib.sha256(jpeg).hexdigest(),
                            motion_score=motion_score,
                            motion_class=(
                                "stable" if motion_score < 2.0 else "changed"
                            ),
                            dropped_frames=self._dropped_frames,
                        )
                        snapshot = FrameSnapshot(
                            frame=frame,
                            sequence=sequence,
                            captured_at=captured_at,
                            thumbnail=thumbnail,
                        )
                        with self._condition:
                            if len(self._frames) == self._frames.maxlen:
                                self._dropped_frames += 1
                            self._frames.append(snapshot)
                            self._condition.notify_all()
        except Exception as error:
            with self._condition:
                self._error = f"NanoKVM MJPEG stream failed ({type(error).__name__})"
                self._condition.notify_all()

    @staticmethod
    def _motion_score(before: bytes, after: bytes) -> float:
        if len(before) != len(after) or not before:
            return 255.0
        return sum(abs(left - right) for left, right in zip(before, after)) / len(
            before
        )


class NanoKvmSession:
    _PASSWORD_KEY = "nanokvm-sipeed-2024"

    def __init__(self, config: NanoKvmConnectionConfig) -> None:
        self.config = config
        self._http: httpx.Client | None = None
        self._ws: websocket.WebSocket | None = None
        self._stream: LatestMjpegStream | None = None
        self._heartbeat_stop = threading.Event()
        self._heartbeat: threading.Thread | None = None
        self._frame_sequence = -1
        self._frame_size: Size | None = None
        self._send_lock = threading.Lock()
        self._cursor_pixel: tuple[int, int] | None = None
        self._sleep = time.sleep

    def connect(self) -> None:
        credentials = load_nanokvm_credentials(self.config.secrets_file)
        base_url = self._normalize_base_url(credentials.hostname)
        client = httpx.Client(
            base_url=base_url,
            timeout=self.config.connect_timeout_seconds,
            follow_redirects=False,
            headers={"Accept": "application/json"},
        )
        try:
            password = self._encrypt_password(credentials.password)
            response = client.post(
                "/api/auth/login",
                json={"username": credentials.username, "password": password},
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("code") != 0:
                raise NanoKvmError("NanoKVM authentication was rejected")
            account = client.get("/api/auth/account")
            account.raise_for_status()
            account_payload = account.json()
            permissions = (account_payload.get("data") or {}).get("permissions", [])
            if "console.control" not in permissions:
                raise NanoKvmError("NanoKVM account lacks console control permission")

            cookie_header = "; ".join(
                f"{name}={value}" for name, value in client.cookies.items()
            )
            if not cookie_header:
                raise NanoKvmError("NanoKVM authentication returned no session cookie")
            ws_url = self._websocket_url(base_url)
            ws = websocket.create_connection(
                ws_url,
                cookie=cookie_header,
                origin=base_url,
                timeout=self.config.connect_timeout_seconds,
            )
        except NanoKvmError:
            client.close()
            raise
        except Exception as error:
            client.close()
            raise NanoKvmError(
                f"NanoKVM connection failed ({type(error).__name__})"
            ) from None
        finally:
            del credentials

        self._http = client
        self._ws = ws
        self._stream = LatestMjpegStream(client, self.config.frame_timeout_seconds)
        self._stream.start()
        self._heartbeat_stop.clear()
        self._heartbeat = threading.Thread(
            target=self._heartbeat_loop,
            name="nanokvm-heartbeat",
            daemon=True,
        )
        self._heartbeat.start()
        self._cursor_pixel = None

    def close(self) -> None:
        self._heartbeat_stop.set()
        if self._heartbeat is not None:
            self._heartbeat.join(timeout=2)
        if self._stream is not None:
            self._stream.close()
        if self._ws is not None:
            self._ws.close()
        if self._http is not None:
            self._http.close()
        self._ws = None
        self._http = None
        self._stream = None
        self._cursor_pixel = None

    def next_frame(self) -> Frame:
        if self._stream is None:
            raise NanoKvmError("NanoKVM session is not connected")
        snapshot = self._stream.newest_stable_frame(self._frame_sequence)
        self._frame_sequence = snapshot.sequence
        self._frame_size = snapshot.frame.size
        return snapshot.frame

    def post_action_frame(
        self, before: Frame, action_started_at: float
    ) -> tuple[Frame, float | None, float]:
        if self._stream is None:
            raise NanoKvmError("NanoKVM session is not connected")
        if before.sequence is None:
            raise NanoKvmError("pre-action frame has no stream sequence")
        snapshot, first_change_ms, stable_ms = self._stream.post_action_frame(
            before.sequence, action_started_at
        )
        if first_change_ms is not None:
            self._cursor_pixel = None
        self._frame_sequence = snapshot.sequence
        self._frame_size = snapshot.frame.size
        return snapshot.frame, first_change_ms, stable_ms

    def click(self, point: Point, hold_seconds: float = 0.04) -> None:
        self._move_to(point)
        self._send_mouse(1, 0, 0, 0)
        time.sleep(hold_seconds)
        self._send_mouse(0, 0, 0, 0)

    def long_press(self, point: Point, hold_seconds: float = 0.8) -> None:
        self.click(point, hold_seconds=hold_seconds)

    def drag(self, start: Point, end: Point, duration_seconds: float = 0.5) -> None:
        self._move_to(start)
        self._send_mouse(1, 0, 0, 0)
        steps = max(5, int(duration_seconds / 0.03))
        start_px = self._point_pixels(start)
        end_px = self._point_pixels(end)
        for step in range(1, steps + 1):
            ratio = step / steps
            x = round(start_px[0] + (end_px[0] - start_px[0]) * ratio)
            y = round(start_px[1] + (end_px[1] - start_px[1]) * ratio)
            previous_x = round(start_px[0] + (end_px[0] - start_px[0]) * ((step - 1) / steps))
            previous_y = round(start_px[1] + (end_px[1] - start_px[1]) * ((step - 1) / steps))
            self._move_pixels(x - previous_x, y - previous_y, buttons=1)
            self._sleep(duration_seconds / steps)
        self._send_mouse(0, 0, 0, 0)

    def scroll(self, point: Point, direction: str, amount: int = 5) -> None:
        self._move_to(point)
        if direction in {"up", "down"}:
            wheel = 1 if direction == "up" else -1
            for _ in range(amount):
                self._send_mouse(0, 0, 0, wheel)
                self._send_mouse(0, 0, 0, 0)
                time.sleep(0.03)
            return
        if direction in {"left", "right"}:
            delta = -0.3 if direction == "left" else 0.3
            end = Point(x=max(0.05, min(0.95, point.x + delta)), y=point.y)
            self.drag(point, end)
            return
        raise ValueError("unsupported scroll direction")

    def type_text(self, text: str) -> None:
        for char in text:
            modifier, code = self._character_report(char)
            self._send_keyboard(modifier, code)
            self._send_keyboard(0, 0)
            time.sleep(0.03)

    def press_home(self) -> None:
        for _ in range(6):
            self._send_mouse(0, 127, -127, 0)
            self._pace_pointer_report()
        self._sleep(0.1)
        for _ in range(30):
            self._send_mouse(0, -127, 127, 0)
            self._pace_pointer_report()
        self._sleep(0.5)
        self._cursor_pixel = None

    def press_back(self) -> None:
        self._tap_key(0x29)

    def open_app(self, app_name: str) -> None:
        self.press_home()
        time.sleep(0.5)
        self.type_text(app_name)
        self._tap_key(0x28)

    def frame_digest(self, frame: Frame) -> str:
        return hashlib.sha256(frame.data).hexdigest()

    def frame_data_url(self, frame: Frame) -> str:
        encoded = b64encode(frame.data).decode("ascii")
        return f"data:{frame.media_type};base64,{encoded}"

    def move_cursor(self, point: Point) -> PointerMoveResult:
        if self._frame_size is None:
            raise NanoKvmError("frame size is unavailable for pointer calibration")
        started = time.perf_counter()
        home_reports = self._home_pointer_top_left()
        target_x, target_y = self._point_pixels(point)
        pointer_x = target_x - self.config.pointer_viewport_left
        pointer_y = target_y - self.config.pointer_viewport_top
        count_x, count_y = self._pixel_delta_to_hid_counts(pointer_x, pointer_y)
        reports = self._move_counts(count_x, count_y)
        self._cursor_pixel = (target_x, target_y)
        return PointerMoveResult(
            requested_point=point,
            stream_pixel_x=target_x,
            stream_pixel_y=target_y,
            hid_count_x=count_x,
            hid_count_y=count_y,
            reports=home_reports + reports,
            duration_ms=(time.perf_counter() - started) * 1000,
            pixels_per_count_x=self.config.pointer_pixels_per_count_x,
            pixels_per_count_y=self.config.pointer_pixels_per_count_y,
        )

    def _move_to(self, point: Point) -> None:
        self.move_cursor(point)

    def _point_pixels(self, point: Point) -> tuple[int, int]:
        if self._frame_size is None:
            raise NanoKvmError("frame size is unavailable")
        x = max(0.0, min(1.0, point.x))
        y = max(0.0, min(1.0, point.y))
        return round(x * (self._frame_size.width - 1)), round(y * (self._frame_size.height - 1))

    def _home_pointer_top_left(self) -> int:
        if self._frame_size is None:
            raise NanoKvmError("frame size is unavailable for pointer calibration")
        width = self.config.pointer_viewport_width
        height = self.config.pointer_viewport_height
        count_x, count_y = self._pixel_delta_to_hid_counts(-width, -height)
        reports = self._move_counts(count_x, count_y)
        self._cursor_pixel = (0, 0)
        return reports

    def _pixel_delta_to_hid_counts(
        self, delta_x: float, delta_y: float
    ) -> tuple[int, int]:
        return (
            round(delta_x / self.config.pointer_pixels_per_count_x),
            round(delta_y / self.config.pointer_pixels_per_count_y),
        )

    def _move_pixels(self, delta_x: int, delta_y: int, buttons: int = 0) -> int:
        count_x, count_y = self._pixel_delta_to_hid_counts(delta_x, delta_y)
        reports = self._move_counts(count_x, count_y, buttons)
        if self._cursor_pixel is not None:
            self._cursor_pixel = (
                self._cursor_pixel[0] + delta_x,
                self._cursor_pixel[1] + delta_y,
            )
        return reports

    def _move_relative(self, delta_x: int, delta_y: int, buttons: int = 0) -> None:
        self._move_counts(delta_x, delta_y, buttons)
        self._cursor_pixel = None

    def _move_counts(self, delta_x: int, delta_y: int, buttons: int = 0) -> int:
        remaining_x, remaining_y = delta_x, delta_y
        reports = 0
        while remaining_x or remaining_y:
            step_x = max(-127, min(127, remaining_x))
            step_y = max(-127, min(127, remaining_y))
            self._send_mouse(buttons, step_x, step_y, 0)
            reports += 1
            remaining_x -= step_x
            remaining_y -= step_y
            self._pace_pointer_report()
        return reports

    def _pace_pointer_report(self) -> None:
        interval = self.config.pointer_report_interval_seconds
        if interval:
            self._sleep(interval)

    def _send_mouse(self, buttons: int, x: int, y: int, wheel: int) -> None:
        report = bytes((2, buttons & 0xFF, x & 0xFF, y & 0xFF, wheel & 0xFF))
        self._send_binary(report)

    def _send_keyboard(self, modifier: int, code: int) -> None:
        report = bytes((1, modifier & 0xFF, 0, code & 0xFF, 0, 0, 0, 0, 0))
        self._send_binary(report)

    def _tap_key(self, code: int) -> None:
        self._send_keyboard(0, code)
        time.sleep(0.04)
        self._send_keyboard(0, 0)

    def _send_binary(self, report: bytes) -> None:
        if self._ws is None:
            raise NanoKvmError("NanoKVM HID WebSocket is not connected")
        try:
            with self._send_lock:
                self._ws.send_binary(report)
        except Exception as error:
            raise NanoKvmError(
                f"NanoKVM HID send failed ({type(error).__name__})"
            ) from None

    def _heartbeat_loop(self) -> None:
        while not self._heartbeat_stop.wait(10):
            try:
                self._send_binary(b"\x00")
            except NanoKvmError:
                return

    @classmethod
    def _normalize_base_url(cls, hostname: str) -> str:
        value = hostname.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            value = f"http://{value}"
        parsed = urlparse(value)
        if not parsed.hostname:
            raise NanoKvmError("NanoKVM hostname is invalid")
        if parsed.hostname.endswith(".local"):
            address = cls._resolve_mdns(parsed.hostname)
            port = f":{parsed.port}" if parsed.port else ""
            parsed = parsed._replace(netloc=f"{address}{port}")
            value = parsed.geturl()
        return value

    @staticmethod
    def _resolve_mdns(hostname: str, timeout: float = 3.0) -> str:
        labels = hostname.rstrip(".").split(".")
        question_name = b"".join(bytes((len(label),)) + label.encode() for label in labels) + b"\x00"
        query = struct.pack("!HHHHHH", 0, 0, 1, 0, 0, 0) + question_name + struct.pack("!HH", 1, 1)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(timeout)
            sock.sendto(query, ("224.0.0.251", 5353))
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                packet, _ = sock.recvfrom(65535)
                address = NanoKvmSession._find_mdns_ipv4(packet)
                if address is not None:
                    return address
        except OSError:
            pass
        finally:
            sock.close()
        raise NanoKvmError("NanoKVM mDNS hostname could not be resolved")

    @staticmethod
    def _find_mdns_ipv4(packet: bytes) -> str | None:
        if len(packet) < 12:
            return None
        _, _, questions, answers, authorities, additional = struct.unpack("!HHHHHH", packet[:12])
        offset = 12
        for _ in range(questions):
            offset = NanoKvmSession._skip_dns_name(packet, offset) + 4
        for _ in range(answers + authorities + additional):
            offset = NanoKvmSession._skip_dns_name(packet, offset)
            if offset + 10 > len(packet):
                return None
            record_type, _, _, length = struct.unpack("!HHIH", packet[offset : offset + 10])
            offset += 10
            if offset + length > len(packet):
                return None
            if record_type == 1 and length == 4:
                return socket.inet_ntoa(packet[offset : offset + 4])
            offset += length
        return None

    @staticmethod
    def _skip_dns_name(packet: bytes, offset: int) -> int:
        while offset < len(packet):
            length = packet[offset]
            if length == 0:
                return offset + 1
            if length & 0xC0 == 0xC0:
                return offset + 2
            offset += length + 1
        return offset

    @classmethod
    def _websocket_url(cls, base_url: str) -> str:
        parsed = urlparse(base_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        return f"{scheme}://{parsed.netloc}/api/ws"

    @classmethod
    def _encrypt_password(cls, password: str) -> str:
        salt = os.urandom(8)
        key_iv = b""
        previous = b""
        while len(key_iv) < 48:
            previous = hashlib.md5(previous + cls._PASSWORD_KEY.encode() + salt).digest()
            key_iv += previous
        cipher = AES.new(key_iv[:32], AES.MODE_CBC, key_iv[32:48])
        encrypted = cipher.encrypt(pad(password.encode(), AES.block_size))
        return quote(b64encode(b"Salted__" + salt + encrypted).decode("ascii"), safe="")

    @staticmethod
    def _character_report(char: str) -> tuple[int, int]:
        if "a" <= char <= "z":
            return 0, 0x04 + ord(char) - ord("a")
        if "A" <= char <= "Z":
            return 0x02, 0x04 + ord(char.lower()) - ord("a")
        if "1" <= char <= "9":
            return 0, 0x1E + ord(char) - ord("1")
        if char == "0":
            return 0, 0x27
        mapping = {
            "\n": (0, 0x28), "\t": (0, 0x2B), " ": (0, 0x2C),
            "-": (0, 0x2D), "_": (0x02, 0x2D), "=": (0, 0x2E),
            "+": (0x02, 0x2E), "[": (0, 0x2F), "]": (0, 0x30),
            ";": (0, 0x33), ":": (0x02, 0x33), "'": (0, 0x34),
            '"': (0x02, 0x34), ",": (0, 0x36), ".": (0, 0x37),
            "/": (0, 0x38), "?": (0x02, 0x38), "!": (0x02, 0x1E),
            "@": (0x02, 0x1F), "#": (0x02, 0x20), "$": (0x02, 0x21),
            "%": (0x02, 0x22), "^": (0x02, 0x23), "&": (0x02, 0x24),
            "*": (0x02, 0x25), "(": (0x02, 0x26), ")": (0x02, 0x27),
        }
        if char not in mapping:
            raise ValueError("unsupported character for NanoKVM keyboard")
        return mapping[char]
