"""Serial transport for one bound LF24. No automatic writes on import or open."""
from __future__ import annotations

import hashlib
import threading
import time

from filelock import FileLock, Timeout as FileLockTimeout
import serial

from .errors import (
    ChecksumError,
    DeviceBusyError,
    FrameError,
    PortOpenError,
    ResponseTimeoutError,
    TransportError,
)
from .protocol import (
    BAUDRATE,
    FRAME_SUFFIX,
    parse_stir_response,
    validate_modbus_read_response,
    validate_modbus_write_response,
)

MAX_ASCII_FRAME = 4096
ASCII_RESPONSE_PREFIX = b"7E:RES:"
CRLF = b"\r\n"
_PACE_LOCK = threading.Lock()
_LAST_COMMAND_END = {}


def port_lock_path(port, settings):
    locks = settings.state_dir / "locks"
    digest = hashlib.sha256(port.casefold().encode("utf-8")).hexdigest()[:20]
    return locks / f"{digest}.lock"


def _wait_for_command_slot(port, gap):
    key = port.casefold()
    while True:
        with _PACE_LOCK:
            wait = _LAST_COMMAND_END.get(key, 0.0) + gap - time.monotonic()
        if wait <= 0:
            return
        time.sleep(wait)


def _mark_command_end(port):
    with _PACE_LOCK:
        _LAST_COMMAND_END[port.casefold()] = time.monotonic()


class SerialBus:
    """One serial handle for a single tool call, with explicit pacing and locking."""

    def __init__(self, port, settings):
        self.port = port
        self._settings = settings
        self._io_lock = threading.RLock()
        self._closed = False
        lock_path = port_lock_path(port, settings)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        # thread_local=False makes a close from another thread release the
        # actual OS lock owned by this handle.
        self._file_lock = FileLock(str(lock_path), thread_local=False)
        try:
            self._file_lock.acquire(timeout=0)
        except FileLockTimeout as exc:
            raise DeviceBusyError(
                f"{port} 正被另一个 LF24 MCP 进程使用。请先关闭占用它的客户端会话；不要并发写入。",
                port=port,
            ) from exc
        try:
            # pyserial opens the real CH340 port. DTR/RTS are left at their defaults.
            self._serial = serial.Serial(
                port=port,
                baudrate=BAUDRATE,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=min(0.05, settings.ascii_timeout_s),
                write_timeout=settings.ascii_timeout_s,
            )
        except (serial.SerialException, OSError, ValueError) as exc:
            self._file_lock.release()
            raise PortOpenError(f"无法打开串口 {port}：{exc}", port=port) from exc

    @property
    def is_open(self):
        return not self._closed and bool(self._serial.is_open)

    def close(self):
        with self._io_lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._serial.close()
            finally:
                self._file_lock.release()

    def _write_locked(self, data):
        try:
            self._serial.reset_input_buffer()
        except (serial.SerialException, OSError) as exc:
            raise TransportError(f"清除 {self.port} 接收缓存失败：{exc}", possibly_sent=False) from exc
        try:
            written = self._serial.write(data)
            self._serial.flush()
        except (serial.SerialException, OSError) as exc:
            raise TransportError(f"写入 {self.port} 失败：{exc}", possibly_sent=True) from exc
        if written is not None and written != len(data):
            raise TransportError(
                f"写入 {self.port} 不完整：{written}/{len(data)} 字节", possibly_sent=True
            )

    def send_ascii(self, frame: bytes):
        """Send SET. There is no ACK; a successful return means only 'sent'."""
        with self._io_lock:
            _wait_for_command_slot(self.port, self._settings.command_gap_s)
            try:
                self._write_locked(frame + CRLF)
            finally:
                _mark_command_end(self.port)

    def request_ascii(self, frame: bytes, expected_block: str):
        with self._io_lock:
            _wait_for_command_slot(self.port, self._settings.command_gap_s)
            try:
                self._write_locked(frame + CRLF)
                deadline = time.monotonic() + self._settings.ascii_timeout_s
                buf = bytearray()
                try:
                    while len(buf) < MAX_ASCII_FRAME:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            break
                        self._serial.timeout = min(0.05, remaining)
                        waiting = getattr(self._serial, "in_waiting", 0) or 1
                        chunk = self._serial.read(max(1, min(waiting, 256)))
                        if not chunk:
                            continue
                        buf.extend(chunk)
                        start = buf.find(ASCII_RESPONSE_PREFIX)
                        end = buf.find(FRAME_SUFFIX, start + len(ASCII_RESPONSE_PREFIX)) if start >= 0 else -1
                        if start >= 0 and end >= 0:
                            raw = bytes(buf[start: end + len(FRAME_SUFFIX)])
                            return parse_stir_response(raw, expected_block)
                except (serial.SerialException, OSError) as exc:
                    raise TransportError(f"读取 {self.port} 失败：{exc}", possibly_sent=True) from exc
                if not buf:
                    raise ResponseTimeoutError(
                        f"等待 LF24 Block {expected_block} 的 RES 超时（未收到字节）",
                        port=self.port,
                        expected_block=str(expected_block),
                    )
                raise ResponseTimeoutError(
                    f"等待 LF24 Block {expected_block} 的 RES 超时或帧尾缺失",
                    port=self.port,
                    expected_block=str(expected_block),
                    partial_ascii=buf.decode("ascii", errors="replace"),
                )
            finally:
                _mark_command_end(self.port)

    def _read_exact(self, size, deadline):
        buf = bytearray()
        while len(buf) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._serial.timeout = min(0.05, remaining)
            chunk = self._serial.read(size - len(buf))
            if chunk:
                buf.extend(chunk)
        return bytes(buf)

    def _modbus_transaction(self, frame, normal_response_length):
        with self._io_lock:
            _wait_for_command_slot(self.port, self._settings.command_gap_s)
            try:
                self._write_locked(frame)
                deadline = time.monotonic() + self._settings.modbus_timeout_s
                try:
                    header = self._read_exact(2, deadline)
                    if len(header) < 2:
                        raise ResponseTimeoutError(
                            "Modbus 响应超时（无前导字节）", port=self.port, outcome_unknown=True
                        )
                    rest_length = 3 if header[1] & 0x80 else normal_response_length - 2
                    rest = self._read_exact(rest_length, deadline)
                except (serial.SerialException, OSError) as exc:
                    raise TransportError(f"读取 {self.port} 失败：{exc}", possibly_sent=True) from exc
                response = header + rest
                expected_length = 5 if header[1] & 0x80 else normal_response_length
                if len(response) != expected_length:
                    raise ResponseTimeoutError(
                        "Modbus 响应不完整", port=self.port, response_hex=response.hex(" "), outcome_unknown=True
                    )
                return response
            finally:
                _mark_command_end(self.port)

    def modbus_write(self, frame: bytes):
        """Write one holding register and return the validated response bytes."""
        response = self._modbus_transaction(frame, 8)
        try:
            return validate_modbus_write_response(frame, response)
        except (ChecksumError, FrameError) as exc:
            exc.details["outcome_unknown"] = True
            raise

    def modbus_read_holding(self, frame: bytes, count: int):
        """Read holding registers with function 0x03 and return validated integer values."""
        response = self._modbus_transaction(frame, 5 + 2 * count)
        try:
            return validate_modbus_read_response(frame, response, count)
        except (ChecksumError, FrameError) as exc:
            # A failed read cannot change hardware state.
            exc.details.setdefault("outcome_unknown", False)
            raise
