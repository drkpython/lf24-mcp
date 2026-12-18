"""MCP surface for a real LF24. Tool descriptions are part of the safety contract."""
from __future__ import annotations

import json

from jsonschema import Draft202012Validator
from mcp import types
from mcp.server import Server

from .errors import LF24Error
from .operations import LF24Operations
from .settings import Settings

_ops: LF24Operations | None = None
_settings: Settings | None = None

INSTRUCTIONS = """LF24 is a REAL laboratory instrument controlled over USB-CH340 serial at 115200 8N1. Your tool calls can change physical hardware.

MODEL: One LF24 has exactly 6 control boards called Blocks (IDs "1".."6"). Each Block has 4 magnetic-stirring channels CH0..CH3. That is 24 stirring positions total. A Block is one board, not a reaction vessel. "block=all" means all six boards of the one bound LF24; it never means all serial devices.

MAGNETIC STIRRING: ASCII frames, for example 7E:SET:CJ:1:0:1500:E8 and 7E:REQ:CJ:1:E8. RPM must be 0 (stop) or an integer from 150 through 3000 inclusive. Values 1..149 are invalid. SET has NO ACK. block=all, ch=all is supported as the confirmed frame 7E:SET:CJ:all:all:{rpm}:E8. A successful send means only command_sent=true. The tool then actively reads REQ for every affected board and strictly checks that the reply is for the requested board with CH0..CH3 each once. target_verified=true requires complete readback where every requested target equals the value sent. actual_at_target_now is only an instantaneous comparison of the just-read actual RPM with the requested RPM; it is not proof of mechanical settling. Do not claim a settled speed from one reading.

LIGHTING: Lighting is WHOLE-BLOCK ONLY; there is no per-channel light tool. Confirmed mapping: Block 1..6 -> Modbus slaves 1..6. set_block_light writes four registers 0x0060, 0x0061, 0x0062, 0x0063 on the selected board's slave, all with the same raw value 0..255. Each write is Modbus RTU function 0x06 and must have a byte-exact echo of that request; only a matching valid 0x86 exception counts as a rejection. Any partial/failed write is an error. register_write_verified=true is protocol-level register acknowledgement ONLY and optical_output_verified is always false; there is no optical readback here.

SAFETY: Start with list_devices. Never guess a serial port. bind_device only when the user explicitly selected that port; CH340 VID is only a candidate hint. Only explicitly bound devices are used. Users can switch a bound device or its USB identity; do not operate a replacement. Never automatically resend a write after timeout/transport failure/outcome unknown. Read state first. rpm=0 is the normal stop command for targeted stirring channels; unbind/uninstall/close-port does NOT stop the instrument and no separate verified emergency-stop or reset command exists.

Report tool statuses and errors faithfully; never invent success or physical measurements. If isError=true, stop subsequent steps that depend on the failed operation."""


def configure(operations: LF24Operations, settings: Settings):
    global _ops, _settings
    _ops = operations
    _settings = settings


def _tool(name, description, properties, required, readonly=False, destructive=False, idempotent=False):
    return types.Tool(
        name=name,
        description="[REAL HARDWARE] " + description,
        inputSchema={
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        annotations=types.ToolAnnotations(
            readOnlyHint=readonly,
            destructiveHint=destructive,
            idempotentHint=idempotent,
            openWorldHint=True,
        ),
    )


def _tools():
    settings = _settings or Settings.from_env()
    device_id = {"type": "string", "minLength": 1, "maxLength": 32, "description": "Device ID returned by bind_device/list_devices."}
    block = {"type": "string", "enum": ["1", "2", "3", "4", "5", "6", "all"], "description": "Control board/Block; 1..6, or all six boards of this device."}
    return [
        _tool("list_devices", "List explicitly bound LF24 devices, current online/offline state, and unbound CH340 candidate ports. Sends no serial commands.", {}, [], readonly=True, idempotent=True),
        _tool(
            "bind_device",
            "Bind one user-confirmed CH340 port as an LF24 after a read-only REQ validates board 1. Changes local binding state only. Do not guess the port; ask the user which port belongs to the LF24.",
            {
                "port": {"type": "string", "minLength": 1, "description": "Exact OS port from list_devices, e.g. COM3."},
                "name": {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_-]{0,31}$", "description": "Optional stable device_id; default LF24-1, LF24-2, ..."},
            },
            ["port"],
        ),
        _tool("unbind_device", "Remove a local binding and its serial handle. Sends no stop command to the instrument; does not stop stirring or turn off light.", {"device_id": device_id}, ["device_id"]),
        _tool(
            "read_stirring",
            "Read real target and actual RPM for one Block or all six Blocks using REQ/RES. Read-only; sends no SET. A failure or partial read is returned with isError=true.",
            {"device_id": device_id, "block": block}, ["device_id", "block"], readonly=True, idempotent=True,
        ),
        _tool(
            "set_stirring",
            "Send one real ASCII SET to a bound LF24, then read affected Blocks to verify TARGET RPM. SET has no ACK. rpm=0 stops; running range is 150..3000 RPM inclusive (1..149 invalid). block=all, ch=all is supported. status=target_verified requires complete matching target readback; actual_at_target_now is only instantaneous actual==requested, not proof of settling. Timeout/mismatch is isError=true. This changes physical stirring.",
            {
                "device_id": device_id,
                "block": block,
                "ch": {"type": "string", "enum": ["0", "1", "2", "3", "all"], "description": "Stirring channel CH0..CH3, or all four channels on each selected board."},
                "rpm": {"type": "integer", "minimum": 0, "maximum": settings.max_rpm, "description": f"Target RPM: 0 to stop, or {settings.min_running_rpm}..{settings.max_rpm} inclusive to run. Values 1..{settings.min_running_rpm - 1} are invalid."},
            },
            ["device_id", "block", "ch", "rpm"], destructive=True,
        ),
        _tool(
            "set_block_light",
            "Set LIGHT for whole Block(s) only. Confirmed mapping: Block 1..6 -> Modbus slaves 1..6; writes registers 0x0060..0x0063 on that board to the same raw value 0..255. Each Modbus 0x06 response must be byte-exact. No per-channel light control exists. isError=true on incomplete/failed writes. register_write_verified is protocol-level only; actual optical output is NOT measured.",
            {
                "device_id": device_id,
                "block": block,
                "value": {"type": "integer", "minimum": 0, "maximum": settings.max_light_raw, "description": f"Raw light value {0}..{settings.max_light_raw}. This is the confirmed setting range, not a physical unit."},
            },
            ["device_id", "block", "value"], destructive=True,
        ),
    ]


APP = Server("lf24-mcp", version="0.3.1", instructions=INSTRUCTIONS)


@APP.list_tools()
async def list_tools():
    return _tools()


def _result(payload, error=False):
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False, indent=2))],
        structuredContent=payload,
        isError=error,
    )


@APP.call_tool(validate_input=False)
async def call_tool(name, arguments):
    if _ops is None:
        raise RuntimeError("LF24 MCP operations were not configured")
    arguments = arguments or {}
    tools = {tool.name: tool for tool in _tools()}
    if name not in tools:
        return _result({
            "ok": False, "simulation": False, "hardware_access": True,
            "status": "invalid_request", "error_code": "unknown_tool", "error": f"未知工具：{name}",
        }, True)
    validation_errors = sorted(Draft202012Validator(tools[name].inputSchema).iter_errors(arguments), key=lambda e: list(e.absolute_path))
    if validation_errors:
        first = validation_errors[0]
        return _result({
            "ok": False, "simulation": False, "hardware_access": True,
            "status": "invalid_request", "error_code": "invalid_request",
            "error": first.message, "path": list(first.absolute_path), "tool": name,
        }, True)
    try:
        if name == "list_devices":
            return _result(_ops.list_devices())
        if name == "bind_device":
            return _result(_ops.bind_device(arguments["port"], arguments.get("name")))
        if name == "unbind_device":
            return _result(_ops.unbind_device(arguments["device_id"]))
        if name == "read_stirring":
            payload, error = _ops.read_stirring(arguments["device_id"], arguments["block"])
            return _result(payload, error)
        if name == "set_stirring":
            payload, error = _ops.set_stirring(arguments["device_id"], arguments["block"], arguments["ch"], arguments["rpm"])
            return _result(payload, error)
        if name == "set_block_light":
            payload, error = _ops.set_block_light(arguments["device_id"], arguments["block"], arguments["value"])
            return _result(payload, error)
        raise LF24Error(f"未知工具：{name}")
    except LF24Error as exc:
        return _result({"ok": False, "simulation": False, "hardware_access": True, **exc.as_dict()}, True)
    except Exception as exc:
        return _result({
            "ok": False,
            "simulation": False,
            "hardware_access": True,
            "status": "error",
            "error_code": "internal_error",
            "error": str(exc),
        }, True)
