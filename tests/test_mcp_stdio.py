import asyncio
import os
from pathlib import Path
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class HardwareMcpStdioTests(unittest.TestCase):
    def run_session(self, check):
        async def runner():
            with tempfile.TemporaryDirectory(prefix="lf24-mcp-stdio-test-") as tmp:
                env = os.environ.copy()
                env["LF24_STATE_DIR"] = tmp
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
            self.assertEqual(init.serverInfo.version, "0.3.2")
            instructions = init.instructions or ""
            for phrase in ("REAL laboratory instrument", "24 stirring positions", "CRLF", "NO ACK", "150 through 3000", "Modbus function 0x03", "register_values_verified", "outcome unknown"):
                self.assertIn(phrase, instructions)
            listing = await session.list_tools()
            self.assertEqual(
                {t.name for t in listing.tools},
                {"list_devices", "bind_device", "unbind_device", "read_stirring", "set_stirring", "read_lights", "set_lights", "set_block_light"},
            )
            by_name = {t.name: t for t in listing.tools}
            for tool in listing.tools:
                self.assertIn("[REAL HARDWARE]", tool.description)
                self.assertIs(tool.inputSchema["additionalProperties"], False)
            self.assertNotIn("ch", by_name["set_block_light"].inputSchema["properties"])
            self.assertEqual(by_name["set_stirring"].inputSchema["properties"]["rpm"]["maximum"], 3000)
            self.assertEqual(by_name["set_block_light"].inputSchema["properties"]["value"]["maximum"], 255)
            self.assertTrue(by_name["read_stirring"].annotations.readOnlyHint)
            self.assertTrue(by_name["set_stirring"].annotations.destructiveHint)
            self.assertTrue(by_name["list_devices"].annotations.idempotentHint)
            self.assertTrue(by_name["read_stirring"].annotations.idempotentHint)
            self.assertTrue(by_name["read_lights"].annotations.idempotentHint)
            self.assertEqual(set(by_name["set_lights"].inputSchema["properties"]["channel"]["enum"]), {"CH1", "CH2", "CH3", "CH4", "all"})
            for write_name in ("bind_device", "unbind_device", "set_stirring", "set_lights", "set_block_light"):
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

    def test_unbound_device_is_refused_with_structured_error(self):
        async def check(session, init, tmp):
            result = await session.call_tool("read_stirring", {"device_id": "LF24-1", "block": "1"})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "device_not_bound")
            result = await session.call_tool("set_stirring", {"device_id": "LF24-1", "block": "1", "ch": "0", "rpm": 800})
            self.assertTrue(result.isError)
            self.assertEqual(result.structuredContent["error_code"], "device_not_bound")

        self.run_session(check)

    def test_schema_rejects_raw_channel_light_and_unknown_fields(self):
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
            result = await session.call_tool("set_stirring", {"device_id": "LF24-1", "block": "1", "ch": "0", "rpm": 1})
            self.assertTrue(result.isError)
            self.assertFalse(result.structuredContent["ok"])
            self.assertEqual(result.structuredContent["error_code"], "invalid_request")
            result = await session.call_tool("set_lights", {"device_id": "LF24-1", "block": "1", "channel": "CH0", "value": 100})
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
