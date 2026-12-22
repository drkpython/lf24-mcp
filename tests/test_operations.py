from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lf24_mcp.errors import (
    ChecksumError,
    DeviceOfflineError,
    FrameError,
    InvalidRequestError,
    ModbusExceptionError,
    ResponseTimeoutError,
    TransportError,
)
from lf24_mcp.hints import GETRPM_USER_MESSAGE
from lf24_mcp.operations import LF24Operations
from lf24_mcp.protocol import BLOCKS, STIR_CHANNELS, build_modbus_write_register
from lf24_mcp.settings import Settings


def positions_for(block, target=800, actual=795):
    return [
        {"block": str(block), "ch": ch, "target_rpm": target, "actual_rpm": actual}
        for ch in STIR_CHANNELS
    ]


class FakeBus:
    def __init__(self):
        self.port = "COM3"
        self.sent = []
        self.requests = []
        self.modbus = []
        self.read_requests = []
        self.light_values = {slave: [0, 0, 0, 0] for slave in range(1, 7)}
        self.force_readback = {}
        self.fail_read_slave = None
        self.read_target = 800
        self.read_actual = 795
        self.fail_read_block = None
        self.wrong_board_block = None
        self.fail_modbus_at = None
        self.modbus_error = None
        self.send_error = None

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
        slave = frame[0]
        register = int.from_bytes(frame[2:4], "big")
        value = int.from_bytes(frame[4:6], "big")
        if slave in self.light_values and 0x60 <= register <= 0x63:
            self.light_values[slave][register - 0x60] = value
        return frame

    def modbus_read_holding(self, frame, count):
        self.read_requests.append(frame)
        slave = frame[0]
        start = int.from_bytes(frame[2:4], "big")
        if slave == self.fail_read_slave:
            raise ResponseTimeoutError("modbus read timeout")
        values = list(self.light_values[slave][start - 0x60:start - 0x60 + count])
        for index, forced in self.force_readback.get(slave, {}).items():
            if 0 <= index < len(values):
                values[index] = forced
        return values


class FakeManager:
    def __init__(self, bus):
        self.bus = bus
        self.opened = 0
        self.closed = 0

    @contextmanager
    def open_bus(self, device_id):
        self.opened += 1
        try:
            yield self.bus
        finally:
            self.closed += 1


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lf24-ops-test-")
        self.settings = Settings(state_dir=Path(self.tmp.name), readback_delay_s=0)
        self.bus = FakeBus()
        self.manager = FakeManager(self.bus)
        self.ops = LF24Operations(self.manager, self.settings)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_all_blocks_exact_and_port_is_reopened_per_call(self):
        payload, error = self.ops.read_stirring("LF24-1", "all")
        self.assertFalse(error)
        self.assertEqual(payload["status"], "read_ok")
        self.assertEqual(len(payload["positions"]), 24)
        self.assertEqual(len(self.bus.requests), 6)
        self.assertEqual((self.manager.opened, self.manager.closed), (1, 1))
        self.ops.read_stirring("LF24-1", "1")
        self.assertEqual((self.manager.opened, self.manager.closed), (2, 2))

    def test_read_error_is_top_level_error_with_evidence(self):
        self.bus.wrong_board_block = "2"
        payload, error = self.ops.read_stirring("LF24-1", "all")
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "partial")
        self.assertTrue(payload["errors"])

    def test_set_stirring_sends_once_then_verifies_target(self):
        payload, error = self.ops.set_stirring("LF24-1", "all", "1", 800)
        self.assertFalse(error)
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:all:1:800:E8"])
        self.assertEqual(self.bus.requests[0][0], b"7E:REQ:CJ:1:E8")
        self.assertEqual(len(self.bus.requests), 6)
        self.assertEqual(payload["status"], "target_verified")
        self.assertTrue(payload["command_sent"])
        self.assertTrue(payload["target_verified"])
        self.assertEqual(len(payload["positions"]), 6)
        self.assertFalse(payload["actual_at_target_now"])
        self.assertTrue(payload["wire_bytes_hex"].endswith("0d 0a"))
        self.assertEqual((self.manager.opened, self.manager.closed), (1, 1))

    def test_set_stirring_mismatch_is_error_and_not_retried(self):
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
        self.assertEqual((self.manager.opened, self.manager.closed), (1, 1))

    def test_send_failure_before_bytes_has_uniform_fields(self):
        self.bus.send_error = TransportError("reset buffer failed", possibly_sent=False)
        payload, error = self.ops.set_stirring("LF24-1", "1", "0", 800)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "send_failed")
        self.assertFalse(payload["command_sent"])

    def test_both_all_sends_confirmed_frame_and_verifies_24_positions(self):
        payload, error = self.ops.set_stirring("LF24-1", "all", "all", 800)
        self.assertFalse(error)
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:all:all:800:E8"])
        self.assertEqual(len(self.bus.requests), 6)
        self.assertEqual(len(payload["positions"]), 24)
        self.assertTrue(payload["target_verified"])

    def test_stirring_speed_range_rejected_before_serial(self):
        for rpm in (-1, 1, 199, 3001):
            with self.assertRaises(InvalidRequestError):
                self.ops.set_stirring("LF24-1", "1", "0", rpm)
        self.assertEqual(self.bus.sent, [])
        for rpm in (0, 200, 3000):
            self.bus.read_target = rpm
            self.bus.read_actual = rpm
            payload, error = self.ops.set_stirring("LF24-1", "1", "0", rpm)
            self.assertFalse(error, payload)
            self.assertTrue(payload["actual_at_target_now"])

    def test_read_lights_all_blocks_and_single_block(self):
        self.bus.light_values = {
            1: [10, 20, 30, 40], 2: [50, 60, 70, 80], 3: [90, 100, 110, 120],
            4: [130, 140, 150, 160], 5: [170, 180, 190, 200], 6: [210, 220, 230, 240],
        }
        payload, error = self.ops.read_lights("LF24-1", "all")
        self.assertFalse(error, payload)
        self.assertEqual(len(payload["blocks"]), 6)
        self.assertEqual(payload["blocks"][0]["channels"], {"CH1": 10, "CH2": 20, "CH3": 30, "CH4": 40})
        self.assertEqual(payload["blocks"][5]["channels"]["CH4"], 240)
        self.assertEqual(len(self.bus.read_requests), 6)
        self.assertEqual(self.bus.read_requests[0].hex(" ").upper(), "01 03 00 60 00 04 44 17")
        self.assertTrue(payload["blocks"][0]["readback_ok"])

    def test_read_lights_partial_is_error(self):
        self.bus.fail_read_slave = 2
        payload, error = self.ops.read_lights("LF24-1", "all")
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "partial")
        self.assertEqual(len(payload["blocks"]), 5)

    def test_single_channel_light_writes_only_one_register_and_reads_back(self):
        payload, error = self.ops.set_lights("LF24-1", "2", "CH2", 150)
        self.assertFalse(error, payload)
        self.assertEqual(self.bus.modbus, [build_modbus_write_register(2, 0x0061, 150)])
        self.assertEqual(self.bus.light_values[2], [0, 150, 0, 0])
        self.assertEqual(len(self.bus.read_requests), 1)
        self.assertEqual(payload["status"], "register_values_verified")
        self.assertTrue(payload["register_write_verified"])
        self.assertTrue(payload["register_readback_verified"])
        self.assertFalse(payload["optical_output_verified"])
        self.assertEqual(payload["readback"][0]["channels"]["CH2"], 150)
        write = payload["acknowledged_writes"][0]
        self.assertRegex(write["attempted_at_utc"], r"^\d{4}-\d{2}-\d{2}T.*Z$")
        self.assertRegex(write["sent_at_utc"], r"^\d{4}-\d{2}-\d{2}T.*Z$")
        self.assertRegex(write["echo_at_utc"], r"^\d{4}-\d{2}-\d{2}T.*Z$")
        self.assertRegex(payload["readback"][0]["observed_at_utc"], r"^\d{4}-\d{2}-\d{2}T.*Z$")

    def test_all_channels_of_one_block_write_all_four_then_readback(self):
        payload, error = self.ops.set_lights("LF24-1", "1", "all", 255)
        self.assertFalse(error, payload)
        self.assertEqual(len(self.bus.modbus), 4)
        self.assertEqual(self.bus.light_values[1], [255, 255, 255, 255])
        self.assertEqual(len(self.bus.read_requests), 1)
        self.assertTrue(payload["register_readback_verified"])

    def test_all_blocks_all_channels_is_24_writes_then_six_readbacks(self):
        payload, error = self.ops.set_lights("LF24-1", "all", "all", 123)
        self.assertFalse(error, payload)
        self.assertEqual(len(self.bus.modbus), 24)
        self.assertEqual(len(self.bus.read_requests), 6)
        self.assertEqual(self.bus.light_values[6], [123, 123, 123, 123])
        self.assertEqual(payload["status"], "register_values_verified")

    def test_all_blocks_one_channel_is_six_writes(self):
        payload, error = self.ops.set_lights("LF24-1", "all", "CH4", 200)
        self.assertFalse(error, payload)
        self.assertEqual(len(self.bus.modbus), 6)
        self.assertTrue(all(frame[0] in range(1, 7) and int.from_bytes(frame[2:4], "big") == 0x63 for frame in self.bus.modbus))
        self.assertEqual(len(self.bus.read_requests), 6)
        self.assertTrue(payload["register_readback_verified"])

    def test_set_block_light_alias_sets_all_four(self):
        payload, error = self.ops.set_block_light("LF24-1", "1", 150)
        self.assertFalse(error, payload)
        self.assertEqual(len(self.bus.modbus), 4)
        self.assertEqual(self.bus.light_values[1], [150, 150, 150, 150])
        self.assertEqual(payload["status"], "register_values_verified")

    def test_light_partial_write_failure_is_error_and_no_readback_claim(self):
        self.bus.fail_modbus_at = 2
        self.bus.modbus_error = ModbusExceptionError(1, 0x06, 2)
        payload, error = self.ops.set_lights("LF24-1", "1", "all", 150)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "partial")
        self.assertEqual(payload["completed_register_writes"], 1)
        self.assertFalse(payload["outcome_unknown"])
        self.assertFalse(payload["register_readback_verified"])
        self.assertEqual(len(self.bus.modbus), 2)
        self.assertEqual(self.bus.read_requests, [])

    def test_light_timeout_is_outcome_unknown(self):
        self.bus.modbus_error = ResponseTimeoutError("timeout", outcome_unknown=True)
        payload, error = self.ops.set_lights("LF24-1", "1", "CH1", 150)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "outcome_unknown")
        self.assertEqual(payload["completed_register_writes"], 0)
        self.assertTrue(payload["outcome_unknown"])

    def test_light_readback_mismatch_is_error_even_when_echo_succeeded(self):
        self.bus.force_readback = {1: {1: 0}}
        payload, error = self.ops.set_lights("LF24-1", "1", "CH2", 150)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "readback_mismatch")
        self.assertTrue(payload["register_write_verified"])
        self.assertFalse(payload["register_readback_verified"])
        self.assertEqual(payload["readback_mismatches"][0]["readback"], 0)

    def test_light_readback_failure_is_error_not_retry(self):
        self.bus.fail_read_slave = 1
        payload, error = self.ops.set_lights("LF24-1", "1", "CH1", 150)
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "readback_failed")
        self.assertTrue(payload["register_write_verified"])
        self.assertFalse(payload["register_readback_verified"])
        self.assertEqual(len(self.bus.modbus), 1)
        self.assertTrue(payload["readback_errors"])

    def test_invalid_light_channel_or_value_rejected_before_serial(self):
        for channel, value in [("CH0", 10), ("ch1", 10), ("all", -1), ("CH1", 256), ("CH1", True), ("CH1", "150")]:
            with self.assertRaises(InvalidRequestError):
                self.ops.set_lights("LF24-1", "1", channel, value)
        self.assertEqual(self.bus.modbus, [])
        self.assertEqual(self.manager.opened, 0)

    def test_canonical_get_stirrer_returns_public_ch1_to_ch4_labels(self):
        payload, error = self.ops.get_stirrer("LF24-1", "all")
        self.assertFalse(error, payload)
        self.assertEqual(len(payload["positions"]), 24)
        self.assertEqual([p["channel"] for p in payload["positions"][:4]], ["CH1", "CH2", "CH3", "CH4"])
        self.assertNotIn("ch", payload["positions"][0])

    def test_canonical_set_stirrer_numeric_channel_maps_to_hardware_zero_based(self):
        payload, error = self.ops.set_stirrer("LF24-1", "1", 2, 800)
        self.assertFalse(error, payload)
        # Public CH2 is the second hardware channel; raw CJ uses index 1.
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:1:1:800:E8"])
        self.assertEqual(payload["requested"], {"block": "1", "channel": 2, "rpm": 800})
        self.assertEqual(payload["hardware_frame_channel"], "1")
        self.assertEqual(len(payload["positions"]), 1)
        self.assertEqual(payload["positions"][0]["channel"], "CH2")
        self.assertEqual(payload["status"], "target_verified")
        self.assertRegex(payload["sent_at_utc"], r"^\d{4}-\d{2}-\d{2}T.*Z$")
        self.assertRegex(payload["positions"][0]["observed_at_utc"], r"^\d{4}-\d{2}-\d{2}T.*Z$")

    def test_set_stirrer_rejects_bad_channel_before_serial(self):
        for channel in (0, 5, "CH1", True, -1):
            with self.assertRaises(InvalidRequestError):
                self.ops.set_stirrer("LF24-1", "1", channel, 800)
        self.assertEqual(self.bus.sent, [])
        self.assertEqual(self.manager.opened, 0)

    def test_get_status_combines_stirrer_and_light_reads(self):
        payload, error = self.ops.get_status("LF24-1")
        self.assertFalse(error, payload)
        self.assertEqual(payload["status"], "read_ok")
        self.assertEqual(len(payload["stirrer"]["positions"]), 24)
        self.assertEqual(len(payload["lights"]["blocks"]), 6)
        self.assertEqual((self.manager.opened, self.manager.closed), (2, 2))

    def test_get_status_partial_is_error(self):
        self.bus.fail_read_slave = 2
        payload, error = self.ops.get_status("LF24-1")
        self.assertTrue(error)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "partial")
        self.assertTrue(payload["lights"]["ok"] is False)

    def test_set_channel_sets_stirrer_confirms_then_sets_same_numbered_light(self):
        payload, error = self.ops.set_channel("LF24-1", 1, 2, 800, 150)
        self.assertFalse(error, payload)
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:1:1:800:E8"])
        self.assertEqual(self.bus.modbus, [build_modbus_write_register(1, 0x0061, 150)])
        self.assertEqual(payload["status"], "channel_verified")
        self.assertTrue(payload["stirrer"]["target_verified"])
        self.assertTrue(payload["lights"]["register_readback_verified"])
        self.assertFalse(payload["lights"]["optical_output_verified"])

    def test_set_channel_invalid_brightness_never_starts_stirrer(self):
        with self.assertRaises(InvalidRequestError):
            self.ops.set_channel("LF24-1", 1, 2, 800, 256)
        self.assertEqual(self.bus.sent, [])
        self.assertEqual(self.bus.modbus, [])
        self.assertEqual(self.manager.opened, 0)

    def test_set_channel_stirrer_failure_does_not_touch_light(self):
        self.bus.read_target = 0
        payload, error = self.ops.set_channel("LF24-1", 1, 2, 800, 150)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "stirrer_not_verified")
        self.assertFalse(payload["light_attempted"])
        self.assertIsNone(payload["lights"])
        self.assertEqual(self.bus.modbus, [])

    def test_set_channel_light_failure_keeps_confirmed_stirrer_and_is_error(self):
        self.bus.fail_read_slave = 1
        payload, error = self.ops.set_channel("LF24-1", 1, 2, 800, 150)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "light_failed_after_stirrer")
        self.assertTrue(payload["light_attempted"])
        self.assertTrue(payload["stirrer"]["target_verified"])
        self.assertFalse(payload["lights"]["ok"])
        self.assertEqual(len(self.bus.sent), 1)
        self.assertEqual(len(self.bus.modbus), 1)

    def test_set_channel_second_phase_unplug_keeps_first_phase_error_evidence(self):
        with patch.object(self.ops, "set_lights", side_effect=DeviceOfflineError("unplugged", device_id="LF24-1")):
            payload, error = self.ops.set_channel("LF24-1", 1, 2, 800, 150)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "light_failed_after_stirrer")
        self.assertTrue(payload["stirrer"]["target_verified"])
        self.assertEqual(payload["lights"]["error_code"], "device_offline")

    def test_apply_all_sets_and_confirms_stirrers_then_all_lights(self):
        payload, error = self.ops.apply_all("LF24-1", 800, 123)
        self.assertFalse(error, payload)
        self.assertEqual(payload["status"], "machine_verified")
        self.assertEqual(self.bus.sent, [b"7E:SET:CJ:all:all:800:E8"])
        self.assertEqual(len(self.bus.modbus), 24)
        self.assertTrue(payload["stirrer"]["target_verified"])
        self.assertTrue(payload["lights"]["register_readback_verified"])

    def test_apply_all_stirrer_failure_does_not_touch_lights(self):
        self.bus.read_target = 0
        payload, error = self.ops.apply_all("LF24-1", 800, 123)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "stirrers_not_verified")
        self.assertFalse(payload["light_attempted"])
        self.assertEqual(self.bus.modbus, [])

    def test_apply_all_invalid_brightness_rejected_before_any_write(self):
        with self.assertRaises(InvalidRequestError):
            self.ops.apply_all("LF24-1", 800, 256)
        self.assertEqual(self.bus.sent, [])
        self.assertEqual(self.bus.modbus, [])
        self.assertEqual(self.manager.opened, 0)

    def test_apply_all_light_failure_after_confirmed_stirrers_is_partial_error(self):
        self.bus.fail_read_slave = 3
        payload, error = self.ops.apply_all("LF24-1", 800, 123)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "lights_failed_after_stirrers")
        self.assertTrue(payload["stirrer"]["target_verified"])
        self.assertFalse(payload["lights"]["ok"])
        self.assertEqual(len(self.bus.modbus), 24)

    def test_device_guide_is_pure_text_without_serial(self):
        payload = self.ops.get_device_guide()
        self.assertEqual(payload["device"], "LF24 parallel photochemical reactor")
        self.assertIn("LF24-COM3", payload["ports"])
        self.assertEqual(payload["workflow_reference"], "AGENT_WORKFLOW.md")
        self.assertIn("does not read papers", payload["planning_boundary"])
        self.assertIn("read_journal", payload["tools"])
        self.assertIn("get_version_info", payload["tools"])
        self.assertIn("journal", payload)
        self.assertEqual(payload["current_version"], "0.7.0")
        self.assertFalse(payload["version_info"]["automatic_update"])
        contention = payload["getrpm_contention"]
        self.assertEqual(contention["user_message"], GETRPM_USER_MESSAGE)
        self.assertIn("GetRPM", contention["mechanism"])
        self.assertIn("不能锁定、抢占、检测、关闭或修改", contention["mcp_cannot"])
        self.assertIn("GetRPM 现在是否开启", contention["ask_user"])
        self.assertIn("只读完整复查", " ".join(contention["recovery_order"]))
        self.assertIn("不能仅凭这些现象 100% 确诊", contention["troubleshooting"][0]["first_check"])
        self.assertIn("不要一律归因于 GetRPM", contention["troubleshooting"][1]["first_check"])
        self.assertIn("PID", contention["troubleshooting"][2]["first_check"])
        self.assertEqual(self.manager.opened, 0)

    def test_partial_read_corruption_hint_mentions_getrpm_user_choice_and_no_retry(self):
        self.bus.wrong_board_block = "2"
        payload, error = self.ops.get_stirrer("LF24-1", "all")
        self.assertTrue(error)
        self.assertEqual(payload["status"], "partial")
        self.assertIn("GetRPM", payload["hint"])
        self.assertIn("用户", payload["hint"])
        self.assertIn("不要自动重发写入", payload["next_step"])
        self.assertIn("GetRPM", payload["errors"][0]["hint"])
        self.assertEqual(payload["errors"][0]["error_code"], "invalid_response")

    def test_no_bytes_timeout_hint_checks_connection_before_getrpm(self):
        self.bus.fail_read_block = "1"
        payload, error = self.ops.get_stirrer("LF24-1", "1")
        self.assertTrue(error)
        self.assertEqual(payload["status"], "failed")
        self.assertIn("连接、电源、端口、驱动、波特率和无线链路", payload["hint"])
        self.assertIn("不能仅凭无回包认定为 GetRPM 占用", payload["hint"])
        self.assertNotIn("回包有串板、乱码", payload["hint"])

    def test_target_mismatch_hint_separates_readback_delay_from_contention(self):
        self.bus.read_target = 0
        payload, error = self.ops.set_stirrer("LF24-1", "1", "all", 1500)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "target_mismatch")
        self.assertIn("回读延迟或 PID", payload["hint"])
        self.assertIn("不等同于串口争用", payload["hint"])
        self.assertIn("get_stirrer", payload["next_step"])
        self.assertEqual(len(self.bus.sent), 1)

    def test_unverified_stirrer_readback_with_corruption_exposes_getrpm_hint_and_no_retry(self):
        self.bus.wrong_board_block = "1"
        payload, error = self.ops.set_stirrer("LF24-1", "1", 1, 1500)
        self.assertTrue(error)
        self.assertEqual(payload["status"], "sent_unverified")
        self.assertEqual(len(self.bus.sent), 1)
        self.assertIn("GetRPM", payload["hint"])
        self.assertIn("不要自动重发写入", payload["hint"])
        self.assertEqual(payload["errors"][0]["error_code"], "invalid_response")

    def test_mixed_get_status_exposes_contention_hint_at_top_level(self):
        self.bus.wrong_board_block = "3"
        payload, error = self.ops.get_status("LF24-1")
        self.assertTrue(error)
        self.assertEqual(payload["status"], "partial")
        self.assertIn("GetRPM", payload["hint"])
        self.assertIn("决定保留哪个控制端", payload["hint"])
        self.assertTrue(payload["stirrer"]["errors"])
        self.assertTrue(payload["lights"]["ok"])

    def test_checksum_error_dict_includes_hint_and_next_step(self):
        payload = ChecksumError("Modbus CRC 不正确", expected_hex="AA", received_hex="BB").as_dict()
        self.assertEqual(payload["error_code"], "checksum_mismatch")
        self.assertIn("GetRPM", payload["hint"])
        self.assertIn("先停止写入", payload["next_step"])


if __name__ == "__main__":
    unittest.main()
