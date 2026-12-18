"""Test a disposable in-memory simulator over stdio. No persistent state."""
import asyncio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import sys

async def run():
    program = sys.executable
    async with stdio_client(StdioServerParameters(command=program, args=["-I", "-m", "lf24_demo"])) as channels:
        async with ClientSession(*channels) as session:
            hello = await session.initialize()
            listing = await session.list_tools()
            assert len(listing.tools) == 5
            assert all(t.inputSchema["additionalProperties"] is False for t in listing.tools)
            async def call(tool, **args):
                r = await session.call_tool(tool, args)
                assert not r.isError, r
                assert r.structuredContent["simulation"] and not r.structuredContent["hardware_access"]
                return r.structuredContent
            assert len((await call("list_devices"))["devices"]) == 2
            for block, ch, rpm, n in [("1","0",1500,1),("all","1",800,6),("1","all",1500,4)]:
                r = await call("set_stirring", device_id="SIM-A", block=block, ch=ch, rpm=rpm)
                assert r["ch"] == ch and r["block"] == block and r["rpm"] == rpm
                assert r["updated"] == n
            for d in ["SIM-A","SIM-B"]:
                fields = dict(device_id=d,block="all")
                positions = (await call("read_stirring", **fields))["positions"]
                assert len(positions) == 24
                for p in positions:
                    expected = 0 if d == 'SIM-B' else 1500 if p['block']=='1' else 800 if p['ch']=='1' else 0
                    assert p['target_rpm'] == expected
            settings = dict(device_id="SIM-B",block="2",value=150)
            await call("set_block_light", **settings)
            for overrides in [dict(ch=2),dict(device_id='COM3'),dict(value=151),dict(block="7")]:
                assert (await session.call_tool("set_block_light",{**settings,**overrides})).isError
            r = await call("read_demo_lights",device_id="SIM-B")
            assert r["blocks"] == {"1":0,"2":150,"3":0,"4":0,"5":0,"6":0}
            print(f"MCP {hello.protocolVersion} | PASS | 5 tools, 2 simulated LF24s. No physical I/O.")

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run the test without Python -O")
    asyncio.run(run())
