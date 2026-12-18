"""Exercise the installed simulator over MCP stdio; never touches hardware."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run():
    program = Path(sys.executable).parent / ("lf24-demo.exe" if os.name == "nt" else "lf24-demo")
    async with stdio_client(StdioServerParameters(command=str(program))) as channels:
        async with ClientSession(*channels) as session:
            hello = await session.initialize()
            listing = await session.list_tools()
            assert len(listing.tools) == 5
            assert all(t.inputSchema["additionalProperties"] is False for t in listing.tools)

            async def call(tool, **args):
                result = await session.call_tool(tool, args)
                assert not result.isError, result
                assert result.structuredContent["simulation"]
                assert not result.structuredContent["hardware_access"]
                return result.structuredContent

            assert len((await call("list_devices"))["devices"]) == 2
            for block, ch, rpm, n in [("1", "0", 1500, 1), ("all", "1", 800, 6), ("1", "all", 1500, 4)]:
                result = await call("set_stirring", device_id="SIM-A", block=block, ch=ch, rpm=rpm)
                assert result["ascii_preview"] == f"7E:SET:CJ:{block}:{ch}:{rpm}:E8"
                assert result["updated"] == n
            for device in ["SIM-A", "SIM-B"]:
                fields = dict(device_id=device, block="all")
                positions = (await call("read_stirring", **fields))["positions"]
                assert len(positions) == 24
                for position in positions:
                    expected = (0 if device == "SIM-B" else 1500 if position["block"] == "1"
                                else 800 if position["ch"] == "1" else 0)
                    assert position["target_rpm"] == expected
            settings = dict(device_id="SIM-B", block="2", value=150)
            await call("set_block_light", **settings)
            for overrides in [dict(ch=2), dict(device_id="COM3"), dict(value=151), dict(block="7")]:
                result = await session.call_tool("set_block_light", {**settings, **overrides})
                assert result.isError
            result = await call("read_demo_lights", device_id="SIM-B")
            assert result["blocks"] == {"1": 0, "2": 150, "3": 0, "4": 0, "5": 0, "6": 0}
            print(f"MCP {hello.protocolVersion} | PASS | 5 tools, 2 simulated LF24s. No physical I/O.")


def main():
    if not __debug__:
        raise SystemExit("Run the self-test without Python -O")
    asyncio.run(run())
