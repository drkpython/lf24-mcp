import json
import time
import unittest
from unittest.mock import patch

from lf24_mcp.version_check import (
    CHECK_TIMEOUT_S,
    CURRENT_VERSION,
    VersionChecker,
    format_update_message,
    is_newer,
    normalize_version,
)


class FakeHttpResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]


class VersionMathTests(unittest.TestCase):
    def test_normalize_and_compare(self):
        self.assertEqual(normalize_version("v0.7.0"), "0.7.0")
        self.assertEqual(normalize_version("V1.2.3-rc.1"), "1.2.3-rc.1")
        self.assertIsNone(normalize_version("latest"))
        self.assertTrue(is_newer("0.8.0", "0.7.0"))
        self.assertTrue(is_newer("v0.8.0", "0.7.0"))
        self.assertTrue(is_newer("0.7.0", "0.7.0-rc.1"))
        self.assertFalse(is_newer("0.7.0", "0.7.0"))
        self.assertFalse(is_newer("0.6.9", "0.7.0"))
        self.assertFalse(is_newer("0.7.0-rc.1", "0.7.0"))
        self.assertFalse(is_newer("not-a-version", "0.7.0"))

    def test_default_timeout_is_short_and_message_matches_contract(self):
        checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=lambda: "0.7.0")
        self.assertEqual(CHECK_TIMEOUT_S, 2.5)
        self.assertEqual(checker.snapshot()["check_timeout_s"], 2.5)
        self.assertEqual(
            format_update_message("0.7.0", "0.6.0"),
            "检测到 LF24 MCP 新版本 0.7.0，当前版本 v0.6.0。可重新运行安装指令更新，不影响当前实验。",
        )


class VersionCheckerTests(unittest.TestCase):
    def test_update_available_and_once_per_session_notice(self):
        checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=lambda: "0.8.0")
        self.assertEqual(checker.snapshot()["check_status"], "pending")
        snapshot = checker.check_once()
        self.assertTrue(snapshot["update_available"])
        self.assertEqual(snapshot["latest_version"], "0.8.0")
        self.assertEqual(snapshot["current_version"], "0.6.0")
        self.assertIn("新版本 0.8.0", snapshot["update_message"])
        self.assertFalse(snapshot["automatic_update"])
        notice = checker.take_notice()
        self.assertTrue(notice["update_available"])
        self.assertEqual(notice["latest_version"], "0.8.0")
        self.assertEqual(notice["update_message"], snapshot["update_message"])
        self.assertIsNone(checker.take_notice())

    def test_up_to_date_or_older_release_produces_no_notice(self):
        for latest in ("0.6.0", "v0.6.0", "0.5.9"):
            checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=lambda latest=latest: latest)
            snapshot = checker.check_once()
            self.assertFalse(snapshot["update_available"], latest)
            self.assertEqual(snapshot["check_status"], "up_to_date")
            self.assertIsNone(snapshot["update_message"])
            self.assertIsNone(checker.take_notice())

    def test_network_or_bad_payload_failure_is_silent_unavailable(self):
        def broken():
            raise OSError("offline")

        checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=broken)
        snapshot = checker.check_once()
        self.assertEqual(snapshot["check_status"], "unavailable")
        self.assertFalse(snapshot["update_available"])
        self.assertIsNone(snapshot["latest_version"])
        self.assertIsNone(snapshot["update_message"])
        self.assertIsNone(checker.take_notice())

    def test_start_is_non_blocking_and_updates_state_in_background(self):
        def slow_fetch():
            time.sleep(0.15)
            return "0.8.0"

        checker = VersionChecker(current_version="0.6.0", enabled=True, fetcher=slow_fetch)
        started = time.monotonic()
        checker.start()
        self.assertLess(time.monotonic() - started, 0.1)
        deadline = time.monotonic() + 2
        while checker.snapshot()["check_status"] == "pending" and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(checker.snapshot()["check_status"], "update_available")
        self.assertTrue(checker.snapshot()["update_available"])

    def test_disabled_skips_thread_and_network(self):
        calls = []
        checker = VersionChecker(
            current_version="0.6.0",
            enabled=False,
            fetcher=lambda: calls.append(1) or "0.9.0",
        )
        checker.start()
        snapshot = checker.snapshot()
        self.assertEqual(snapshot["check_status"], "disabled")
        self.assertFalse(snapshot["update_available"])
        self.assertEqual(calls, [])

    def test_fetch_latest_uses_github_api_and_short_timeout(self):
        response = FakeHttpResponse({"tag_name": "v0.8.0"})
        with patch("lf24_mcp.version_check.urllib.request.urlopen", return_value=response) as opener:
            checker = VersionChecker(current_version="0.6.0", enabled=True)
            snapshot = checker.check_once()
        self.assertEqual(snapshot["latest_version"], "0.8.0")
        self.assertTrue(snapshot["update_available"])
        request = opener.call_args.args[0]
        self.assertIn("/repos/drkpython/lf24-mcp/releases/latest", request.full_url)
        self.assertEqual(opener.call_args.kwargs["timeout"], 2.5)
        self.assertIn("application/vnd.github+json", request.get_header("Accept"))

    def test_fetch_latest_rejects_non_semver_tag(self):
        response = FakeHttpResponse({"tag_name": "latest"})
        with patch("lf24_mcp.version_check.urllib.request.urlopen", return_value=response):
            snapshot = VersionChecker(current_version="0.6.0", enabled=True).check_once()
        self.assertEqual(snapshot["check_status"], "unavailable")
        self.assertFalse(snapshot["update_available"])

    def test_current_version_constant_is_semver(self):
        self.assertIsNotNone(normalize_version(CURRENT_VERSION))


if __name__ == "__main__":
    unittest.main()
