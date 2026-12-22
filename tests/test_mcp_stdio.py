import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from lf24_mcp.hints import GETRPM_USER_MESSAGE


class HardwareMcpStdioTests(unittest.TestCase):
    def run_session(self, check):
        async def runner():
            with tempfile.TemporaryDirectory(prefix="lf24-mcp-stdio-test-") as tmp:
                env = os.environ.copy()
                env["LF24_STATE_DIR"] = tmp
                # Offline tests must never make a background version-check request.
                env["LF24_UPDATE_CHECK"] = "0"
                src = str(Path(__file__).resolve().parents[1] / "src")
                env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
                # Launch the working-tree package, not a previously installed wheel.
                params = StdioServerParameters(command=sys.executable, args=["-m", "lf24_mcp"], env=env)
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as session:
                        init = await session.initialize()
                        await check(session, init, Path(tmp))

        asyncio.run(runner())

    def test_handshake_tools_and_llm_instructions(self):
        async def check(session, init, tmp):
            self.assertEqual(init.serverInfo.name, "lf24-mcp")
            self.assertEqual(init.serverInfo.version, "0.7.0")
            instructions = init.instructions or ""
            for phrase in ("REAL parallel photochemical reactor", "CH1..CH4", "200..3000", "CRLF", "SET has no ACK", "scan_ports", "LF24-COM3", "Modbus function 0x03", "register_values_verified", "200 ms", "PLANNING AND CLAIM BOUNDARY", "NOT full literature replication", "stirrers set and confirmed first, then lights set and confirmed", "external chiller", "electrical power only", "JOURNAL: For actual lab records", "read_journal", "append_journal_note", "MORE THAN ONE MASTER / GETRPM CONTENTION", "GetRPM", "read-only recheck", "never auto-resend SET", "VERSION / UPDATE (INFORMATIONAL ONLY)", "get_version_info", "one brief update notice"):
                self.assertIn(phrase, instructions)
            listing = await session.list_tools()
            names = {t.name for t in listing.tools}
            self.assertEqual(names, {
                "get_device_guide", "get_version_info", "scan_ports", "list_devices", "bind_device", "unbind_device",
                "get_status", "get_stirrer", "set_stirrer", "get_lights", "set_lights", "set_channel", "apply_all",
                "read_journal", "append_journal_note",
                "read_stirring", "read_lights", "set_stirring", "set_block_light",
            })
            by_name = {t.name: t for t in listing.tools}
            for tool in listing.tools:
                if tool.name == "get_version_info":
                    self.assertIn("[LOCAL INFO]", tool.description)
                elif tool.name in ("read_journal", "append_journal_note"):
                    self.assertIn("[LOCAL JOURNAL]", tool.description)
                else:
                    self.assertIn("[REAL HARDWARE]", tool.description)
                self.assertIs(tool.inputSchema["additionalProperties"], False)
            self.assertNotIn("ch", by_name["set_block_light"].inputSchema["properties"])
            self.assertEqual(by_name["set_stirrer"].inputSchema["properties"]["rpm"]["maximum"], 3000)
            self.assertEqual(by_name["set_block_light"].inputSchema["properties"]["value"]["maximum"], 255)
            self.assertTrue(by_name["get_stirrer"].annotations.readOnlyHint)
            self.assertTrue(by_name["set_stirrer"].annotations.destructiveHint)
            self.assertTrue(by_name["list_devices"].annotations.idempotentHint)
            self.assertTrue(by_name["get_stirrer"].annotations.idempotentHint)
            self.assertTrue(by_name["get_lights"].annotations.idempotentHint)
            self.assertEqual(set(by_name["set_lights"].inputSchema["properties"]["channel"]["enum"]), {"CH1", "CH2", "CH3", "CH4", "all"})
            self.assertFalse(by_name["scan_ports"].annotations.readOnlyHint)
            self.assertTrue(by_name["read_journal"].annotations.readOnlyHint)
            self.assertTrue(by_name["get_version_info"].annotations.readOnlyHint)
            self.assertTrue(by_name["get_version_info"].annotations.idempotentHint)
            self.assertFalse(by_name["append_journal_note"].annotations.idempotentHint)
            for write_name in ("bind_device", "unbind_device", "set_stirrer", "set_stirring", "set_lights", "set_block_light", "set_channel", "apply_all"):
                self.assertFalse(by_name[write_name].annotations.idempotentHint, write_name)

        self.run_session(check)

    def test_list_devices_sends_nothing_and_reports_unbound(self):
        async def check(session, init, tmp):
            result = await session.call_tool("list_devices", {})
            self.assertFalse(result.isError, result)
            payload = result.structuredContent
            self.assertTrue(payload["ok"])
            self.assertFalse(payload["simulation"])
            self.assertTrue(payload["hardware_access"])
            self.assertEqual(payload["devices"], [])
            self.assertIn("unbound_candidate_ports", payload)

        self.run_session(check)

    def test_journal_records_actual_tool_call_and_agent_note(self):
        async def check(session, init, tmp):
            listing = await session.call_tool("list_devices", {})
            self.assertFalse(listing.isError)
            note = await session.call_tool("append_journal_note", {"text": "准备 Block2 复核；尚未写入设备。", "tags": ["plan", "block2"]})
            self.assertFalse(note.isError, note)
            self.assertEqual(note.structuredContent["status"], "note_recorded")
            self.assertEqual(note.structuredContent["event"]["kind"], "note")
            first = await session.call_tool("read_journal", {"limit": 10})
            self.assertFalse(first.isError, first)
            events = first.structuredContent["events"]
            self.assertGreaterEqual(len(events), 2)
            tools = [e.get("tool") for e in events if e.get("kind") == "tool_result"]
            self.assertIn("list_devices", tools)
            notes = [e for e in events if e.get("kind") == "note"]
            self.assertEqual(notes[-1]["text"], "准备 Block2 复核；尚未写入设备。")
            self.assertEqual(notes[-1]["tags"], ["plan", "block2"])
            self.assertTrue(all("ts_utc" in e and "event_id" in e for e in events))
            self.assertTrue(all("session_elapsed_ms" in e for e in events))
            # Reading the journal must not append a read_journal event itself.
            second = await session.call_tool("read_journal", {"limit": 10})
            self.assertEqual(second.structuredContent["total_matching"], first.structuredContent["total_matching"])

        self.run_session(check)

    def test_failed_hardware_write_is_journaled_with_intent_and_error_result(self):
        async def check(session, init, tmp):
            failed = await session.call_tool("set_stirrer", {"device_id": "LF24-1", "block": 1, "channel": 1, "rpm": 800})
            self.assertTrue(failed.isError)
            log = await session.call_tool("read_journal", {"limit": 10})
            events = log.structuredContent["events"]
            intents = [e for e in events if e.get("kind") == "tool_intent" and e.get("tool") == "set_stirrer"]
            results = [e for e in events if e.get("kind") == "tool_result" and e.get("tool") == "set_stirrer"]
            self.assertEqual(len(intents), 1)
            self.assertEqual(len(results), 1)
            self.assertEqual(intents[0]["call_id"], results[0]["call_id"])
            self.assertTrue(results[0]["is_error"])
            self.assertEqual(results[0]["result"]["error_code"], "device_not_bound")
            self.assertIn("duration_ms", results[0])

        self.run_session(check)

    def test_device_guide_is_readable_without_hardware(self):
        async def check(session, init, tmp):
            result = await session.call_tool("get_device_guide", {})
            self.assertFalse(result.isError, result)
            payload = result.structuredContent
            self.assertEqual(payload["device"], "LF24 parallel photochemical reactor")
            self.assertIn("CH1-CH4", payload["channels"])
            self.assertIn("LF24-COM3", payload["ports"])
            self.assertEqual(payload["workflow_reference"], "AGENT_WORKFLOW.md")
            self.assertIn("append_journal_note", payload["tools"])
            self.assertIn("journal", payload)
            self.assertIn("never call partial mechanical or raw-light execution full literature replication", payload["planning_boundary"])
            self.assertIn("there is no special lights-off-first ordering rule", payload["planning_boundary"])
            self.assertIn("external chiller", payload["planning_boundary"])
            self.assertIn("electrical-drive/raw-setting fraction", payload["ranges"]["light_raw"])
            contention = payload["getrpm_contention"]
            self.assertEqual(contention["user_message"], GETRPM_USER_MESSAGE)
            self.assertIn("GetRPM", contention["mechanism"])
            self.assertIn("不能锁定、抢占、检测、关闭或修改", contention["mcp_cannot"])
            self.assertIn("GetRPM 现在是否开启", contention["ask_user"])
            self.assertTrue(any("只读完整复查" in step for step in contention["recovery_order"]))
            self.assertIn("get_version_info", payload["tools"])
            self.assertFalse(payload["version_info"]["automatic_update"])
            self.assertEqual(payload["current_version"], "0.7.0")

        self.run_session(check)

    def test_version_info_is_read_only_and_reports_disabled_check_in_offline_tests(self):
        async def check(session, init, tmp):
            result = await session.call_tool("get_version_info", {})
            self.assertFalse(result.isError, result)
            payload = result.structuredContent
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["status"], "version_info")
            self.assertEqual(payload["current_version"], "0.7.0")
            self.assertFalse(payload["update_available"])
            self.assertEqual(payload["check_status"], "disabled")
            self.assertFalse(payload["automatic_update"])
            self.assertFalse(payload["hardware_access"])
            self.assertFalse(payload["serial_access"])
            # Version information is not hardware activity and should not create a journal event.
            log = await session.call_tool("read_journal", {"limit": 10})
            self.assertEqual(log.structuredContent["total_matching"], 0)

        self.run_session(check)

    def test_unbound_device_is_refused_with_structured_error(self):
        async def check(session, init, tmp):
            result = await session.call_tool("get_stirrer", {"device_id": "LF24-1", "block": 1})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "device_not_bound")
            result = await session.call_tool("set_stirrer", {"device_id": "LF24-1", "block": 1, "channel": 1, "rpm": 800})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "device_not_bound")

        self.run_session(check)

    def test_schema_rejects_invalid_channels_and_unknown_fields(self):
        async def check(session, init, tmp):
            result = await session.call_tool("set_block_light", {"device_id": "LF24-1", "block": "1", "value": 100, "ch": "2"})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_stirring", {"device_id": "LF24-1", "block": "1", "ch": "0", "rpm": 800, "force": True})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_block_light", {"device_id": "LF24-1", "block": "1", "value": 1000})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_stirrer", {"device_id": "LF24-1", "block": 1, "channel": 1, "rpm": 199})
            self.assertTrue(result.isError)
            self.assertFalse(result.structuredContent["ok"])
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_stirrer", {"device_id": "LF24-1", "block": 1, "channel": 0, "rpm": 800})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_stirrer", {"device_id": "LF24-1", "block": 1, "channel": "CH1", "rpm": 800})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_channel", {"device_id": "LF24-1", "block": 1, "channel": 5, "rpm": 800, "brightness": 100})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_lights", {"device_id": "LF24-1", "slave": 1, "channel": "CH0", "value": 100})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")

        self.run_session(check)

    def test_binding_unknown_port_fails_without_creating_registry(self):
        async def check(session, init, tmp):
            result = await session.call_tool("bind_device", {"port": "LF24_DOES_NOT_EXIST"})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "device_not_bound")
            self.assertFalse((tmp / "devices.json").exists())

        self.run_session(check)


if __name__ == "__main__":
    unittest.main()
