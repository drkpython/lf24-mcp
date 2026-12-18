import tempfile
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import patch

from lf24_mcp.errors import (
    DeviceBusyError,
    FrameError,
    ModbusEchoError,
    ModbusExceptionError,
    ResponseTimeoutError,
    TransportError,
)
from lf24_mcp.settings import Settings
from lf24_mcp.transport import SerialBus


class FakeSerial:
    """Scriptable in-memory serial handle; no OS serial port is touched."""

    replies = []

    def __init__(self, **kwargs):
        self.port = kwargs["port"]
        self.timeout = kwargs.get("timeout", 0.05)
        self.is_open = True
        self.tx = []
        self.rx = bytearray()
        self.write_error = None

    def reset_input_buffer(self):
        pass

    def write(self, data):
        self.tx.append(bytes(data))
        if self.write_error:
            raise self.write_error
        if self.rx is not None and len(self.rx) == 0 and self.__class__.replies:
            self.rx.extend(self.__class__.replies.pop(0))
        return len(data)

    def flush(self):
        pass

    def read(self, size):
        if not self.rx:
            time.sleep(0.001)
            return b""
        chunk = bytes(self.rx[: min(size, 2)])  # Deliberately split frames into tiny chunks.
        del self.rx[: len(chunk)]
        return chunk

    def close(self):
        self.is_open = False


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lf24-transport-test-")
        self.settings = Settings(
            state_dir=Path(self.tmp.name), ascii_timeout_s=0.15, modbus_timeout_s=0.08, readback_delay_s=0
        )
        FakeSerial.replies = []
        self.patcher = patch("lf24_mcp.transport.serial.Serial", FakeSerial)
        self.fake_serial_cls = self.patcher.start()
        self.bus = SerialBus("COM-TEST", self.settings)

    def tearDown(self):
        self.bus.close()
        self.patcher.stop()
        self.tmp.cleanup()

    def test_request_ascii_reads_chunked_frame_and_strictly_parses(self):
        sample = b"7E:RES:1:CH0:1500:1495:CH1:800:795:CH2:0:0:CH3:2000:2000:E8"
        FakeSerial.replies.append(sample + b"\r\n")
        positions = self.bus.request_ascii(b"7E:REQ:CJ:1:E8", "1")
        self.assertEqual(len(positions), 4)
        self.assertEqual(self.bus._serial.tx, [b"7E:REQ:CJ:1:E8"])

    def test_request_ascii_rejects_wrong_board(self):
        FakeSerial.replies.append(b"7E:RES:2:CH0:0:0:CH1:0:0:CH2:0:0:CH3:0:0:E8")
        with self.assertRaises(FrameError):
            self.bus.request_ascii(b"7E:REQ:CJ:1:E8", "1")

    def test_request_ascii_timeout_is_explicit(self):
        with self.assertRaises(ResponseTimeoutError):
            self.bus.request_ascii(b"7E:REQ:CJ:1:E8", "1")

    def test_set_without_reply_returns_after_write(self):
        started = time.monotonic()
        self.bus.send_ascii(b"7E:SET:CJ:1:0:1500:E8")
        self.assertLess(time.monotonic() - started, 0.1)
        self.assertEqual(self.bus._serial.tx, [b"7E:SET:CJ:1:0:1500:E8"])

    def test_write_error_marks_possibly_sent(self):
        self.bus._serial.write_error = OSError("gone")
        with self.assertRaises(TransportError) as caught:
            self.bus.send_ascii(b"7E:SET:CJ:1:0:1500:E8")
        self.assertTrue(caught.exception.details["possibly_sent"])

    def test_modbus_exact_echo(self):
        frame = bytes.fromhex("01 06 00 61 00 96 58 7A")
        FakeSerial.replies.append(frame)
        self.assertEqual(self.bus.modbus_write(frame), frame)

    def test_modbus_rejects_stale_echo(self):
        request = bytes.fromhex("01 06 00 61 00 96 58 7A")
        stale = bytes.fromhex("01 06 00 60 00 96 09 BA")
        FakeSerial.replies.append(stale)
        with self.assertRaises(ModbusEchoError):
            self.bus.modbus_write(request)

    def test_modbus_exception_is_raised(self):
        request = bytes.fromhex("01 06 00 61 00 96 58 7A")
        FakeSerial.replies.append(bytes.fromhex("01 86 02 C3 A1"))
        with self.assertRaises(ModbusExceptionError):
            self.bus.modbus_write(request)

    def test_modbus_timeout_sets_outcome_unknown(self):
        with self.assertRaises(ResponseTimeoutError) as caught:
            self.bus.modbus_write(bytes.fromhex("01 06 00 61 00 96 58 7A"))
        self.assertTrue(caught.exception.details["outcome_unknown"])

    def test_second_thread_cannot_open_same_port(self):
        errors = []

        def other():
            try:
                SerialBus("COM-TEST", self.settings)
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=other)
        thread.start()
        thread.join(5)
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], DeviceBusyError)

    def test_close_releases_port_for_reopen(self):
        self.bus.close()
        self.bus = SerialBus("COM-TEST", self.settings)
        self.assertTrue(self.bus.is_open)

    def test_close_from_another_thread_releases_os_lock(self):
        errors = []

        def closer():
            try:
                self.bus.close()
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=closer)
        thread.start()
        thread.join(5)
        self.assertEqual(errors, [])
        self.assertFalse(self.bus.is_open)
        self.bus = SerialBus("COM-TEST", self.settings)
        self.assertTrue(self.bus.is_open)


if __name__ == "__main__":
    unittest.main()
