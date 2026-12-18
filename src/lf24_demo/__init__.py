"""LF24 client interoperability demo. No serial driver and no USB access."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import closing
import sqlite3
from pathlib import Path

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

DEVICES = ("SIM-A", "SIM-B")
BOARDS = tuple(map(str, range(1, 7)))
CHANNELS = ("0", "1", "2", "3")
APP = Server("lf24-demo", version="0.2.0", instructions=(
    "This is a software simulator. Never describe results as physical measurements. "
    "这是 LF24 模拟器。请明确标注模拟数据，不能连接或控制真机。"
))


def choice(items, description):
    return {"type": "string", "enum": list(items), "description": description}


DEVICE = choice(DEVICES, "Virtual device identifier. No implicit device.")
BLOCK = choice((*BOARDS, "all"), "Board 1 through 6, or all boards of this device.")
CH = choice((*CHANNELS, "all"), "Magnetic stirrer CH0 to CH3 or all four on each chosen board.")


def tool(name, description, fields, readonly):
    return types.Tool(
        name=name, description="[SIMULATION ONLY] " + description,
        inputSchema={"type": "object", "properties": fields, "required": list(fields),
                     "additionalProperties": False},
        annotations=types.ToolAnnotations(readOnlyHint=readonly, destructiveHint=False,
                                          idempotentHint=True, openWorldHint=False),
    )


TOOLS = [
    tool("list_devices", "List two virtual LF24 units. No USB discovery.", {}, True),
    tool("read_stirring", "Read simulated targets and idealized RPM for one board or the whole unit.",
         {"device_id": DEVICE, "block": BLOCK}, True),
    tool("set_stirring", "Update virtual targets and preview the ASCII frame. Nothing is transmitted.",
         {"device_id": DEVICE, "block": BLOCK, "ch": CH,
          "rpm": {"type": "integer", "minimum": 0, "maximum": 2000,
                  "description": "Simulation limit only. Not a device rating."}}, False),
    tool("set_block_light", "Update a virtual board's raw light setting. No per-channel light control.",
         {"device_id": DEVICE, "block": BLOCK,
          "value": {"type": "integer", "minimum": 0, "maximum": 150,
                    "description": "Raw demonstration value (0-150). No physical unit or conversion."}}, False),
    tool("read_demo_lights", "Read the simulator's memory. This is not a hardware readback command.",
         {"device_id": DEVICE}, True),
]


@APP.list_tools()
async def tools():
    return TOOLS


def open_db(path):
    db = sqlite3.connect(path, timeout=3)
    db.execute("CREATE TABLE IF NOT EXISTS sim(device TEXT, board TEXT, slot TEXT, "
               "v INTEGER NOT NULL, PRIMARY KEY(device, board, slot))")
    return db


def execute(db, name, args):
    base = {"simulation": True, "hardware_access": False}
    if name == "list_devices":
        return {**base, "devices": [{"device_id": d, "blocks": 6, "positions": 24,
                                      "light_control": "block_only"} for d in DEVICES]}
    if name not in {t.name for t in TOOLS}:
        raise ValueError("Unknown tool")
    device = args["device_id"]
    block = args.get("block", "all")
    boards = BOARDS if block == "all" else (block,)
    base["device_id"] = device
    if name in ("read_stirring", "read_demo_lights"):
        state = {(b, c): v for b, c, v in db.execute(
            "SELECT board,slot,v FROM sim WHERE device=?", (device,))}
        if name == "read_demo_lights":
            return {**base, "source": "simulator_memory",
                    "blocks": {b: state.get((b, "light"), 0) for b in boards}}
        rows = []
        for b in boards:
            for c in CHANNELS:
                rpm = state.get((b, c), 0)
                rows.append({"block": b, "ch": c, "target_rpm": rpm, "simulated_rpm": rpm})
        return {**base, "model": "ideal_instant_response", "positions": rows}
    if name == "set_stirring":
        ch = args["ch"]
        slots = CHANNELS if ch == "all" else (ch,)
        value = int(args["rpm"])
        base.update(ascii_preview=f"7E:SET:CJ:{block}:{ch}:{value}:E8", ch=ch, rpm=value)
    else:
        slots, value = ("light",), int(args["value"])
        base["raw_value"] = value
    with db:
        db.executemany("INSERT OR REPLACE INTO sim VALUES (?,?,?,?)",
                       [(device, b, s, value) for b in boards for s in slots])
    return {**base, "status": "simulated_only", "block": block, "updated": len(slots)*len(boards)}


async def serve(state):
    with closing(open_db(state)) as db:
        @APP.call_tool(validate_input=True)
        async def dispatch(name, arguments):
            return execute(db, name, arguments)

        async with stdio_server() as (rx, tx):
            await APP.run(rx, tx, APP.create_initialization_options())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared-demo", action="store_true",
                        help="Share virtual state across local clients for this OS account.")
    parser.add_argument("--self-test", action="store_true",
                        help="Run the MCP stdio self-test in memory, then exit.")
    flags = parser.parse_args()
    if flags.self_test:
        from .verify import main as run_self_test
        run_self_test()
        return
    path = ":memory:"
    if flags.shared_demo:
        folder = Path.home() / ".lf24-mcp-demo"
        folder.mkdir(mode=0o700, exist_ok=True)
        path = str(folder / "simulation.sqlite3")
    asyncio.run(serve(path))
