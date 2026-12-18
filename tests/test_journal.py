from pathlib import Path
import re
import tempfile
import unittest

from lf24_mcp.errors import JournalError
from lf24_mcp.journal import Journal, new_session_id, utc_iso, utc_now_ns


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lf24-journal-test-")
        self.journal = Journal(Path(self.tmp.name))
        self.session = new_session_id()

    def tearDown(self):
        self.tmp.cleanup()

    def note(self, text, **kwargs):
        return self.journal.append_note(
            session_id=self.session,
            session_elapsed_ms=utc_now_ns() // 1_000_000,
            text=text,
            **kwargs,
        )

    def test_append_notes_and_page_backwards(self):
        first = self.note("第一条", tags=["a"], device_id="LF24-COM3")
        second = self.note("第二条")
        third = self.note("第三条", tags=["b", "c"])
        page = self.journal.read(limit=2)
        self.assertTrue(page["ok"])
        self.assertEqual([e["text"] for e in page["events"]], ["第二条", "第三条"])
        self.assertTrue(page["has_more"])
        self.assertEqual(page["next_before_event_id"], second["event_id"])
        older = self.journal.read(limit=2, before_event_id=page["next_before_event_id"])
        self.assertEqual([e["text"] for e in older["events"]], ["第一条"])
        self.assertFalse(older["has_more"])
        self.assertEqual(third["tags"], ["b", "c"])
        self.assertEqual(first["device_id"], "LF24-COM3")

    def test_filters_and_time_fields(self):
        self.note("COM3 note", device_id="LF24-COM3")
        self.note("other")
        payload = self.journal.read(limit=10, device_id="LF24-COM3")
        self.assertEqual([e["text"] for e in payload["events"]], ["COM3 note"])
        event = payload["events"][0]
        self.assertRegex(event["ts_utc"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{9}Z$")
        self.assertIsInstance(event["ts_unix_ns"], int)
        self.assertGreaterEqual(event["session_elapsed_ms"], 0)
        self.assertEqual(event["ts_utc"], utc_iso(event["ts_unix_ns"]))

    def test_missing_cursor_is_an_error_not_silent_empty(self):
        self.note("only")
        with self.assertRaises(JournalError):
            self.journal.read(limit=1, before_event_id="does-not-exist")

    def test_events_are_one_json_object_per_line_and_include_results_flag(self):
        self.journal.append({
            "event_id": "e1",
            "ts_utc": "2026-12-19T01:00:00.000000000Z",
            "session_id": self.session,
            "kind": "tool_result",
            "tool": "list_devices",
            "result": {"ok": True, "large": "payload"},
        })
        raw = list((Path(self.tmp.name) / "journal").glob("*.jsonl"))
        self.assertEqual(len(raw), 1)
        self.assertEqual(len([line for line in raw[0].read_text(encoding="utf-8").splitlines() if line.strip()]), 1)
        light = self.journal.read(limit=1, include_results=False)
        self.assertNotIn("result", light["events"][0])
        full = self.journal.read(limit=1, include_results=True)
        self.assertEqual(full["events"][0]["result"]["large"], "payload")


if __name__ == "__main__":
    unittest.main()
