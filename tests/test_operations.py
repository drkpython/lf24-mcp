from pathlib import Path
import tempfile
import unittest

from lf24_mcp.errors import (
    FrameError,
    InvalidRequestError,
    ModbusExceptionError,
    ResponseTimeoutError,
    TransportError,
)
from lf24_mcp.operations import LF24Operations
from lf24_mcp.protocol import BLOCKS, STIR_CHANNELS, build_modbus_write_register
from lf24_mcp.settings import Settings


def positions_for(block, target=800, actual=795):
    return [
        {"block": str(block), "ch": ch, "target_rpm": target, "actual_rpm": actual}
        for ch in STIR_CHANNELS
    ]


class FakeBus:
    def __init__(self, manager=None, device_id=None):
        self.port = "COM3"
        self.sent = []
        self.requests = []
        self.modbus = []
        self.read_target = 800
        self.read_actual = 795
        self.fail_read_block = None
        self.wrong_board_block = None
        self.fail_modbus_at = None
        self.modbus_error = None
        self.send_error = None
        self.manager = manager
        self.device_id = device_id

    def send_ascii(self, frame):
        self.sent.append(frame)
        if self.send_error:
            raise self.send_error

    def request_ascii(self, frame, expected_block):
        self.requests.append((frame, expected_block))
        if self.fail_read_block == expected_block:
            raise ResponseTimeoutError("read timeout", expected_block=expected_block)
        if self.wrong_board_block == expected_block:
            raise FrameError("wrong board")
        return positions_for(expected_block, self.read_target, self.read_actual)

    def modbus_write(self, frame):
        self.modbus.append(frame)
        if self.modbus_error is not None and (
            self.fail_modbus_at is None or len(self.modbus) == self.fail_modbus_at
        ):
            raise self.modbus_error
        return frame


class FakeManager:
    def __init__(self, bus):
        self.bus = bus
        self.invalidated = []

    def get_bus(self, device_id):
        return self.bus

    def invalidate(self, device_id, bus=None):
        self.invalidated.append((device_id, bus))


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lf24-ops-test-")
        self.settings = Settings(state_dir=Path(self.tmp.name), readback_delay_s=0)
        self.bus = FakeBus()
        self.manager = FakeManager(self.bus)
        self.ops = LF24Operations(self.manager, self.settings)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_all_blocks_exact(self):
        payload, error = self.ops.read_stirring("LF24-1", "all")
        self.assertFalse(error)
        self.assertEqual(payload["status"], "read_ok")
        self.assertEqual(len(payload["positions"]), 24)
        self.assertEqual(len(self.bus.requests), 6)

    def test_read_error_is_top_level_error_with_evidence(self):
        self.bus.wrong_board_block = "2"
        payload, error = self.ops.read_stirring("LF24-1", "all")
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "partial")
        self.assertTrue(payload["errors"])

    def test_set_stirring_sends_once_then_verifies_target(self):
        self.bus.read_target = 800
        payload, error = self.ops.set_stirring("LF24-1", "all", "1", 800)
        self.assertFalse(error)
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:all:1:800:E8"])
        self.assertEqual(len(self.bus.requests), 6)
        self.assertEqual(payload["status"], "target_verified")
        self.assertTrue(payload["command_sent"])
        self.assertTrue(payload["target_verified"])
        self.assertEqual(len(payload["positions"]), 6)
        self.assertFalse(payload["actual_at_target_now"])  # 795 != 800, no fake settled claim.

    def test_set_stirring_target_mismatch_is_error_and_not_retried(self):
        self.bus.read_target = 0
        payload, error = self.ops.set_stirring("LF24-1", "1", "all", 1500)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "target_mismatch")
        self.assertFalse(payload["target_verified"])
        self.assertEqual(len(self.bus.sent), 1)
        self.assertEqual(len(payload["target_mismatches"]), 4)

    def test_set_stirring_timeout_is_sent_unverified(self):
        self.bus.fail_read_block = "1"
        payload, error = self.ops.set_stirring("LF24-1", "1", "0", 1500)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "sent_unverified")
        self.assertTrue(payload["command_sent"])
        self.assertFalse(payload["target_verified"])
        self.assertEqual(len(self.bus.sent), 1)

    def test_transport_error_after_write_is_outcome_unknown_not_retried(self):
        self.bus.send_error = TransportError("connection lost", possibly_sent=True)
        payload, error = self.ops.set_stirring("LF24-1", "1", "0", 1500)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "outcome_unknown")
        self.assertFalse(payload["ok"])
        self.assertIsNone(payload["command_sent"])
        self.assertEqual(len(self.bus.sent), 1)
        self.assertEqual(self.bus.requests, [])
        self.assertTrue(self.manager.invalidated)

    def test_send_failure_before_bytes_has_uniform_fields(self):
        self.bus.send_error = TransportError("reset buffer failed", possibly_sent=False)
        payload, error = self.ops.set_stirring("LF24-1", "1", "0", 800)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "send_failed")
        self.assertFalse(payload["command_sent"])
        self.assertTrue(self.manager.invalidated)

    def test_both_all_sends_confirmed_frame_and_verifies_24_positions(self):
        payload, error = self.ops.set_stirring("LF24-1", "all", "all", 800)
        self.assertFalse(error)
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:all:all:800:E8"])
        self.assertEqual(len(self.bus.requests), 6)
        self.assertEqual(len(payload["positions"]), 24)
        self.assertTrue(payload["target_verified"])

    def test_stirring_speed_range_rejected_before_serial(self):
        for rpm in (-1, 1, 149, 3001):
            with self.assertRaises(InvalidRequestError):
                self.ops.set_stirring("LF24-1", "1", "0", rpm)
        self.assertEqual(self.bus.sent, [])
        for rpm in (0, 150, 3000):
            self.bus.read_target = rpm
            self.bus.read_actual = rpm
            payload, error = self.ops.set_stirring("LF24-1", "1", "0", rpm)
            self.assertFalse(error, payload)
            self.assertTrue(payload["actual_at_target_now"])

    def test_light_success_requires_every_echo_but_not_optical_measurement(self):
        payload, error = self.ops.set_block_light("LF24-1", "1", 150)
        self.assertFalse(error)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["register_write_verified"])
        self.assertFalse(payload["optical_output_verified"])
        self.assertEqual(len(self.bus.modbus), 4)
        self.assertEqual(
            [frame.hex(" ").upper() for frame in self.bus.modbus],
            [
                "01 06 00 60 00 96 09 BA", "01 06 00 61 00 96 58 7A",
                "01 06 00 62 00 96 A8 7A", "01 06 00 63 00 96 F9 BA",
            ],
        )

    def test_light_all_blocks_is_24_writes(self):
        payload, error = self.ops.set_block_light("LF24-1", "all", 150)
        self.assertFalse(error)
        self.assertEqual(payload["expected_register_writes"], 24)
        self.assertEqual(payload["completed_register_writes"], 24)
        self.assertEqual(self.bus.modbus[0][0], 1)
        self.assertEqual(self.bus.modbus[-1][0], 6)

    def test_light_max_255_accepted_and_256_rejected(self):
        payload, error = self.ops.set_block_light("LF24-1", "1", 255)
        self.assertFalse(error, payload)
        before = len(self.bus.modbus)
        with self.assertRaises(InvalidRequestError):
            self.ops.set_block_light("LF24-1", "1", 256)
        self.assertEqual(len(self.bus.modbus), before)

    def test_light_partial_failure_is_error_and_stops_further_writes(self):
        self.bus.fail_modbus_at = 2
        self.bus.modbus_error = ModbusExceptionError(1, 0x06, 2)
        payload, error = self.ops.set_block_light("LF24-1", "1", 150)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "partial")
        self.assertEqual(payload["completed_register_writes"], 1)
        self.assertFalse(payload["outcome_unknown"])
        self.assertEqual(len(self.bus.modbus), 2)
        self.assertIn("failure", payload)

    def test_light_timeout_is_outcome_unknown(self):
        self.bus.modbus_error = ResponseTimeoutError("timeout", outcome_unknown=True)
        payload, error = self.ops.set_block_light("LF24-1", "1", 150)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "outcome_unknown")
        self.assertEqual(payload["completed_register_writes"], 0)
        self.assertTrue(payload["outcome_unknown"])
        self.assertEqual(len(self.bus.modbus), 1)

    def test_invalid_light_channel_or_value_rejected_before_serial(self):
        for value in (-1, 256, True, "150"):
            with self.assertRaises(InvalidRequestError):
                self.ops.set_block_light("LF24-1", "1", value)
        self.assertEqual(self.bus.modbus, [])


if __name__ == "__main__":
    unittest.main()
