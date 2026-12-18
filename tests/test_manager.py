import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from filelock import FileLock

from lf24_mcp.errors import (
    DeviceBusyError,
    DeviceIdentityError,
    DeviceNotFoundError,
    DeviceOfflineError,
    InvalidRequestError,
    ResponseTimeoutError,
)
from lf24_mcp.manager import DeviceManager, _auto_device_id
from lf24_mcp.protocol import STIR_CHANNELS
from lf24_mcp.settings import Settings
from lf24_mcp.transport import port_lock_path


def port_info(device="COM3", vid=0x1A86, pid=0x7523, serial_number="USB-1", location="1-3:1.0"):
    return SimpleNamespace(
        device=device, vid=vid, pid=pid, serial_number=serial_number, location=location,
        description="USB-SERIAL CH340", manufacturer="wch.cn", product="USB Serial", hwid="USB VID:PID",
    )


def stir_block(block):
    return [
        {"block": str(block), "ch": ch, "target_rpm": 0, "actual_rpm": 0}
        for ch in STIR_CHANNELS
    ]


class RecordingBus:
    instances = []
    behavior = {}

    def __init__(self, port, settings):
        self.port = port
        self.closed = False
        self.requests = []
        self.light_reads = []
        self.cfg = self.__class__.behavior.get(port, {})
        self.__class__.instances.append(self)

    @property
    def is_open(self):
        return not self.closed

    def request_ascii(self, frame, expected_block):
        self.requests.append((frame, expected_block))
        if not self.cfg.get("stir", True):
            raise ResponseTimeoutError("stir probe timeout")
        return stir_block(expected_block)

    def modbus_read_holding(self, frame, count):
        self.light_reads.append(frame)
        if not self.cfg.get("light", True):
            raise ResponseTimeoutError("light probe timeout")
        return [0, 0, 0, 0]

    def close(self):
        self.closed = True


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lf24-manager-test-")
        self.settings = Settings(state_dir=Path(self.tmp.name), readback_delay_s=0)
        RecordingBus.instances = []
        RecordingBus.behavior = {}
        self.ports = [port_info()]
        self.patcher = patch("lf24_mcp.manager.SerialBus", RecordingBus)
        self.patcher.start()
        self.manager = DeviceManager(self.settings, port_lister=lambda: self.ports)

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def bind(self, name=None):
        return self.manager.bind_device("COM3", name)

    def test_listing_never_opens_or_sends(self):
        payload = self.manager.list_devices()
        self.assertEqual(payload["devices"], [])
        self.assertEqual(payload["unbound_candidate_ports"][0]["port"], "COM3")
        self.assertEqual(RecordingBus.instances, [])
        self.assertFalse((Path(self.tmp.name) / "devices.json").exists())

    def test_bind_validates_present_port_then_probes_read_only_and_closes(self):
        with self.assertRaises(DeviceNotFoundError):
            self.manager.bind_device("COM9")
        self.assertEqual(RecordingBus.instances, [])
        result = self.bind()
        self.assertEqual(result["device_id"], "LF24-1")
        self.assertEqual(len(result["probe_block1"]), 4)
        self.assertEqual(len(RecordingBus.instances), 1)
        self.assertTrue(RecordingBus.instances[0].closed)
        self.assertEqual(RecordingBus.instances[0].requests, [(b"7E:REQ:CJ:1:E8", "1")])
        self.assertIn("LF24-1", self.manager._registry["devices"])
        self.assertTrue((Path(self.tmp.name) / "devices.json").exists())

    def test_auto_device_id_uses_port_name(self):
        self.assertEqual(_auto_device_id("COM3"), "LF24-COM3")
        self.assertEqual(_auto_device_id("/dev/ttyUSB0"), "LF24-ttyUSB0")

    def test_scan_all_ports_identifies_strictly_and_autobinds_by_com(self):
        self.ports = [
            port_info(device="COM1", vid=None, pid=None, serial_number=None, location=None),
            port_info(device="COM3"),
            port_info(device="COM5", vid=0x1A86, serial_number="MODBUS-ONLY"),
        ]
        RecordingBus.behavior = {
            "COM1": {"stir": False, "light": False},
            "COM3": {"stir": True, "light": True},
            "COM5": {"stir": False, "light": True},
        }
        result = self.manager.scan_ports(probe=True)
        self.assertEqual(result["auto_bound"], ["LF24-COM3"])
        rows = {row["port"]: row for row in result["ports"]}
        self.assertEqual(rows["COM1"]["device_id"], None)
        self.assertEqual(rows["COM3"]["device_id"], "LF24-COM3")
        self.assertTrue(rows["COM3"]["probe"]["lf24"])
        self.assertEqual(rows["COM5"]["device_id"], None)
        self.assertTrue(rows["COM5"]["probe"]["light_only_candidate"])
        self.assertFalse(rows["COM5"]["probe"]["lf24"])
        self.assertEqual(list(self.manager._registry["devices"]), ["LF24-COM3"])
        self.assertEqual(self.manager._registry["devices"]["LF24-COM3"]["port"], "COM3")
        self.assertEqual(len(RecordingBus.instances), 3)
        self.assertTrue(all(bus.closed for bus in RecordingBus.instances))
        self.assertEqual([r for bus in RecordingBus.instances for r in bus.requests], [(b"7E:REQ:CJ:1:E8", "1")] * 3)

    def test_scan_probe_false_never_opens_serial(self):
        result = self.manager.scan_ports(probe=False)
        self.assertEqual(result["ports"][0]["port"], "COM3")
        self.assertEqual(result["auto_bound"], [])
        self.assertEqual(RecordingBus.instances, [])
        self.assertEqual(self.manager._registry["devices"], {})

    def test_scan_migrates_old_manual_binding_to_com_name(self):
        self.manager.bind_device("COM3", "OLD-NAME")
        result = self.manager.scan_ports(probe=True)
        self.assertEqual(result["auto_bound"], ["LF24-COM3"])
        self.assertEqual(set(self.manager._registry["devices"]), {"LF24-COM3"})
        with self.manager.open_bus("LF24-COM3") as bus:
            self.assertTrue(bus.is_open)

    def test_bind_refuses_duplicate_or_bad_name(self):
        self.bind()
        with self.assertRaises(InvalidRequestError):
            self.manager.bind_device("COM3", "other")
        with self.assertRaises(InvalidRequestError):
            self.manager.bind_device("COM3", "LF24-1")
        with self.assertRaises(InvalidRequestError):
            self.manager.bind_device("COM3", "bad name")

    def test_each_open_bus_call_opens_and_closes_fresh_handle(self):
        self.bind()
        with self.manager.open_bus("LF24-1") as first:
            self.assertTrue(first.is_open)
        self.assertTrue(first.closed)
        with self.manager.open_bus("LF24-1") as second:
            self.assertIsNot(first, second)
            self.assertTrue(second.is_open)
        self.assertTrue(second.closed)
        online = self.manager.list_devices()["devices"][0]
        self.assertEqual(online["status"], "online")
        self.assertEqual(online["port"], "COM3")

    def test_unbind_removes_binding_without_sending_stop(self):
        self.bind()
        before = len(RecordingBus.instances)
        self.manager.unbind_device("LF24-1")
        self.assertEqual(len(RecordingBus.instances), before)
        with self.assertRaises(DeviceNotFoundError):
            with self.manager.open_bus("LF24-1"):
                pass
        self.assertEqual(self.manager.list_devices()["unbound_candidate_ports"][0]["port"], "COM3")

    def test_unplug_offline_then_replug_uses_fresh_handle(self):
        self.bind()
        self.ports = []
        with self.assertRaises(DeviceOfflineError):
            with self.manager.open_bus("LF24-1"):
                pass
        self.assertEqual(self.manager.list_devices()["devices"][0]["status"], "offline")
        self.ports = [port_info()]
        with self.manager.open_bus("LF24-1") as bus:
            self.assertTrue(bus.is_open)
        self.assertTrue(bus.closed)

    def test_same_port_different_identity_is_rejected(self):
        self.bind()
        self.ports = [port_info(serial_number="USB-2", location="1-4:1.0")]
        with self.assertRaises(DeviceIdentityError):
            with self.manager.open_bus("LF24-1"):
                pass
        device = self.manager.list_devices()["devices"][0]
        self.assertEqual(device["status"], "identity_changed")

    def test_com_changes_but_full_usb_fingerprint_matches(self):
        self.bind()
        self.ports = [port_info(device="COM7")]
        with self.manager.open_bus("LF24-1") as bus:
            self.assertEqual(bus.port, "COM7")
        self.assertEqual(self.manager.list_devices()["devices"][0]["port"], "COM7")

    def test_two_physical_units_get_distinct_ids(self):
        self.ports = [
            port_info(device="COM3", serial_number="USB-1", location="1-3:1.0"),
            port_info(device="COM5", serial_number="USB-2", location="1-4:1.0"),
        ]
        self.assertEqual(self.manager.bind_device("COM3")["device_id"], "LF24-1")
        self.assertEqual(self.manager.bind_device("COM5")["device_id"], "LF24-2")
        with self.manager.open_bus("LF24-1") as a:
            self.assertEqual(a.port, "COM3")
        with self.manager.open_bus("LF24-2") as b:
            self.assertEqual(b.port, "COM5")
        self.assertEqual(self.manager.list_devices()["unbound_candidate_ports"], [])

    def test_missing_serial_is_not_a_wildcard(self):
        self.ports = [port_info(serial_number=None)]
        self.bind()
        self.ports = [port_info(serial_number="USB-OTHER")]
        with self.assertRaises(DeviceIdentityError):
            with self.manager.open_bus("LF24-1"):
                pass
        self.assertEqual(self.manager.list_devices()["devices"][0]["status"], "identity_changed")

    def test_missing_location_is_not_a_wildcard(self):
        self.ports = [port_info(location=None)]
        self.bind()
        self.ports = [port_info(location="9-9:9.0")]
        with self.assertRaises(DeviceIdentityError):
            with self.manager.open_bus("LF24-1"):
                pass
        self.assertEqual(self.manager.list_devices()["devices"][0]["status"], "identity_changed")

    def test_missing_both_requires_same_com(self):
        self.ports = [port_info(serial_number=None, location=None)]
        self.bind()
        with self.manager.open_bus("LF24-1") as bus:
            self.assertEqual(bus.port, "COM3")
        self.ports = [port_info(serial_number=None, location=None, device="COM7")]
        with self.assertRaises(DeviceOfflineError):
            with self.manager.open_bus("LF24-1"):
                pass

    def test_second_manager_reloads_instead_of_overwriting_bindings(self):
        second = DeviceManager(self.settings, port_lister=lambda: self.ports)
        self.assertEqual(self.manager.bind_device("COM3", "UNIT-A")["device_id"], "UNIT-A")
        self.ports.append(port_info(device="COM5", serial_number="USB-2", location="1-4:1.0"))
        self.assertEqual(second.bind_device("COM5", "UNIT-B")["device_id"], "UNIT-B")
        names = {d["device_id"] for d in self.manager.list_devices()["devices"]}
        self.assertEqual(names, {"UNIT-A", "UNIT-B"})

    def test_other_process_sees_binding_removed(self):
        self.bind()
        second = DeviceManager(self.settings, port_lister=lambda: self.ports)
        self.manager.unbind_device("LF24-1")
        with self.assertRaises(DeviceNotFoundError):
            with second.open_bus("LF24-1"):
                pass

    def test_unbind_refuses_while_external_port_guard_held(self):
        self.bind()
        path = port_lock_path("COM3", self.settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        guard = FileLock(str(path), timeout=0, thread_local=False)
        guard.acquire()
        try:
            with self.assertRaises(DeviceBusyError):
                self.manager.unbind_device("LF24-1")
        finally:
            guard.release()
        self.assertEqual(self.manager.list_devices()["devices"][0]["status"], "online")
        self.assertEqual(self.manager.unbind_device("LF24-1")["device_id"], "LF24-1")
        self.assertEqual(self.manager.list_devices()["devices"], [])

    def test_bind_save_failure_does_not_mutate_memory(self):
        with patch.object(self.manager, "_write_registry", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.bind()
        self.assertEqual(self.manager._registry["devices"], {})
        self.assertNotIn("LF24-1", {d["device_id"] for d in self.manager.list_devices()["devices"]})

    def test_unbind_save_failure_keeps_binding(self):
        self.bind()
        with patch.object(self.manager, "_write_registry", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.manager.unbind_device("LF24-1")
        self.assertIn("LF24-1", self.manager._registry["devices"])
        self.assertEqual(self.manager.list_devices()["devices"][0]["status"], "online")
        self.assertEqual(self.manager.unbind_device("LF24-1")["device_id"], "LF24-1")


if __name__ == "__main__":
    unittest.main()
