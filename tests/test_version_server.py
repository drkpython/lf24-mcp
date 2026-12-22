import json
import unittest

from lf24_mcp import server
from lf24_mcp.version_check import VersionChecker


class ServerUpdateNoticeTests(unittest.TestCase):
    def setUp(self):
        self.old_checker = server._version_checker

    def tearDown(self):
        server._version_checker = self.old_checker

    def install_checker(self, latest):
        checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=lambda: latest)
        checker.check_once()
        server._version_checker = checker
        return checker

    def test_notice_is_attached_once_to_successful_tool_response_only(self):
        self.install_checker("0.8.0")
        error_result = server._result({"ok": False, "error_code": "invalid_request"}, True)
        self.assertNotIn("update_available", error_result.structuredContent)

        first = server._result({"ok": True, "status": "read_ok"})
        self.assertTrue(first.structuredContent["update_available"])
        self.assertEqual(first.structuredContent["latest_version"], "0.8.0")
        self.assertEqual(first.structuredContent["current_version"], "0.6.0")
        self.assertIn("检测到 LF24 MCP 新版本 0.8.0，当前版本 v0.6.0。", first.structuredContent["update_message"])
        self.assertIn("update_message", first.content[0].text)
        json.loads(first.content[0].text)

        second = server._result({"ok": True, "status": "read_ok"})
        self.assertNotIn("update_available", second.structuredContent)

    def test_version_info_payload_exposes_update_even_after_notice(self):
        checker = self.install_checker("0.8.0")
        server._result({"ok": True})
        payload = server._version_info_payload()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["status"], "version_info")
        self.assertEqual(payload["current_version"], "0.6.0")
        self.assertEqual(payload["latest_version"], "0.8.0")
        self.assertTrue(payload["update_available"])
        self.assertEqual(payload["check_status"], "update_available")
        self.assertFalse(payload["automatic_update"])
        self.assertFalse(payload["hardware_access"])
        self.assertFalse(payload["serial_access"])
        self.assertEqual(payload["update_message"], checker.snapshot()["update_message"])

    def test_no_notice_when_current_or_unavailable(self):
        for latest in ("0.6.0", "0.5.9"):
            self.install_checker(latest)
            result = server._result({"ok": True, "status": "read_ok"})
            self.assertNotIn("update_available", result.structuredContent)

        def offline():
            raise OSError("offline")

        checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=offline)
        checker.check_once()
        server._version_checker = checker
        payload = server._version_info_payload()
        self.assertFalse(payload["update_available"])
        self.assertEqual(payload["check_status"], "unavailable")
        self.assertNotIn("update_available", server._result({"ok": True}).structuredContent)


if __name__ == "__main__":
    unittest.main()
