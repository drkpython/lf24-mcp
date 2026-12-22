"""MCP surface for a real LF24. Tool descriptions are part of the safety contract."""
from __future__ import annotations

import json
import secrets
import time

from jsonschema import Draft202012Validator
from mcp import types
from mcp.server import Server

from .errors import LF24Error
from .journal import Journal, new_event_id, new_session_id, utc_iso, utc_now_ns
from .operations import LF24Operations
from .settings import Settings
from .version_check import CURRENT_VERSION, VersionChecker

_ops: LF24Operations | None = None
_settings: Settings | None = None
_journal: Journal | None = None
_session_id: str | None = None
_session_started_mono_ns: int = time.monotonic_ns()
_version_checker: VersionChecker | None = None

WRITE_TOOLS = {"set_stirrer", "set_stirring", "set_lights", "set_block_light", "set_channel", "apply_all"}
EXCLUDED_AUTO_LOG = {"get_device_guide", "read_journal", "append_journal_note", "get_version_info"}

INSTRUCTIONS = """LF24 is a REAL parallel photochemical reactor controlled over one USB-CH340 serial port at 115200 8N1. Tool calls can change physical motion and light output.

MODEL: 6 Blocks ("1".."6"). Each Block has one magnetic-stirrer board and one light control board. Both have four channels, publicly named CH1..CH4. For magnetic CJ frames the hardware uses CH0..CH3, so the server maps public CH1..CH4 to hardware CH0..CH3 (MCP CH1 = hardware CH0, ..., MCP CH4 = hardware CH3). Stirrer tools take numeric channel 1..4 or "all"; light tools take "CH1".."CH4" or "all". Blocks 1..6 correspond to Modbus light slaves 1..6. Stirrer and light boards share the same serial port. "all"/"all" means the one bound LF24, never every serial device.

DISCOVERY / DEVICE_ID: scan_ports(probe=true) scans ALL serial ports with read-only probes (strict stirrer REQ and Modbus 0x03 read), identifies LF24 by a valid strict stirrer reply, and auto-binds it using the port name: COM3 -> device_id "LF24-COM3"; /dev/ttyUSB0 -> "LF24-ttyUSB0". A generic Modbus answer alone is not enough to auto-bind. There is NO global select_port: every hardware operation requires the explicit device_id from scan_ports/list_devices. Bindings can be removed with unbind_device. The serial port is opened per operation/tool call and closed afterward. Within one MCP process every command is paced at least 200 ms after the previous command ended; this is not a cross-software arbiter. Registers are read back after writes; never auto-retry an unknown-outcome write.

MORE THAN ONE MASTER / GETRPM CONTENTION (FIELD-CRITICAL): The LF24 master-box touchscreen/HMI has a GetRPM function that continuously polls stirrers on the same communication link and has priority over external MCP. MCP thread/file locks and per-call close only coordinate MCP itself; MCP cannot lock, preempt, detect, close, or modify the HMI's GetRPM or other serial pollers. If bytes arrive but replies show a wrong board (e.g. requested Block 1 got Board 4), non-ASCII/garbled data, CRC errors, missing/partial Blocks, or a get_status with some Blocks OK and some failed: FIRST suspect another poller on the same link, especially the master-box touchscreen GetRPM — but do not diagnose from the symptom alone, and do not report confirmed instrument/cable/MCP damage. Completely no response: first check connection, power, port/driver, baud rate and radio/LoRa link; do not blame GetRPM by default. On anomalies: stop dependent writes, ask the user whether GetRPM is enabled and which control side they want. If the user keeps GetRPM, do not use MCP control concurrently. If the user hands control to MCP, the USER must first pause/close GetRPM and other pollers (touchscreen, serial assistants), then MCP does a complete read-only recheck; never auto-close/reconfigure the touchscreen, disable plugins, reset serial drivers, replug, or retry to win the port. Unknown write outcome: never auto-resend SET; distinguish completed/partial/unknown and never claim verified full shutdown. There is no verified global emergency stop; serial reset, closing software or disabling a plugin is not a stop. A legal readback that merely differs from the targeted stirrer RPM (no wrong-board/garbled/CRC errors) may be readback delay or PID settling, not contention: wait, then read-only get_stirrer; do not change PID, timeouts, or retry policy. Error results carry hint/next_step; detailed user wording is in get_device_guide().getrpm_contention and HARDWARE.md.

MAGNETIC STIRRING: ASCII frames on the wire end with CRLF, e.g. 7E:SET:CJ:1:0:1500:E8\\r\\n for Block 1 hardware CH0 (public CH1). RPM is 0 (stop) or 200..3000 inclusive; 1..199 and >3000 are rejected. SET has no ACK. Public block=all, channel=all sends hardware 7E:SET:CJ:all:all:{rpm}:E8. set_stirrer reads REQ for every affected board after SET; target_verified=true only if every requested public channel reports target equal to the requested RPM. Hardware replies use CH0..CH3; the service converts them to public CH1..CH4. Boot text before a genuine 7E:RES:...:E8 frame is tolerated, but wrong board, missing/duplicate/unknown channels or bad fields are rejected. actual_at_target_now is only an instantaneous actual==requested comparison, not mechanical settling.

LIGHTING: read_lights/get_lights use Modbus function 0x03 to read the four light registers CH1..CH4 = 0x0060..0x0063, raw values 0..255. 0 is off; 255 is the maximum drive setting. Supplied power data may be electrical power only (e.g. 5 W / 5000 mW class per source, exact value per customer BOM), not optical power or irradiance; do not convert electrical power to optical output. A spoken percentage or "half brightness" is an approximate electrical-drive/raw-setting fraction unless the customer BOM provides calibration; do not hard-code a physical equivalence. set_lights can change one CH or all four channels of selected slave(s); block/slave="all" covers six boards. Each 0x06 write must be byte-exact echo; after all writes, read back via 0x03 and require status=register_values_verified. register_write_verified is echo confirmation, register_readback_verified is register-value confirmation, optical_output_verified is always false. Any incomplete/failed write or failed/mismatched readback is isError=true.

COMBINED WRITES (sequential, never atomic): set_channel(device_id, block, channel, rpm, brightness) first sets and confirms that public stirrer channel, and only if confirmed sets the same-numbered light channel then reads it back. apply_all(device_id, rpm, brightness) first sets and confirms all stirrers, then all lights. If the first phase fails, the second is NOT attempted. If the second phase fails, the first phase is already done and the result is isError=true with partial evidence; it is not rolled back.

PLANNING AND CLAIM BOUNDARY: This server exposes controls; it does NOT retrieve or read papers, validate DOI/PMID, design experiments, or measure optical/reaction results. Those are external agent responsibilities. Before writes, separate conditions into directly controllable+read-back (RPM target, raw light register), approximate (raw brightness as an electrical-drive stand-in), and unavailable/unverified (wavelength/spectrum, calibrated optical power/irradiance, timed profiles, temperature/pH, external chiller status, reaction outcome). Use the customer-specific BOM/configuration for that exact instrument when supplied; otherwise mark unknown. High-power setups may need an external chiller that MCP cannot control or verify; the operator must confirm cooling readiness. Obtain explicit user choice before writing. A mechanical-only run or raw-light setting is NOT full literature replication; agent-assisted human-confirmed execution is NOT an unmanned autonomous closed loop. Use one ordering everywhere: stirrers set and confirmed first, then lights set and confirmed; there is no special lights-off-first rule. See repository AGENT_WORKFLOW.md for the full workflow.

SAFETY: Start with scan_ports (or list_devices if already bound). Never guess a port from a device name; auto-binding is by user-authorized read-only identification. Users may switch a bound device or USB identity; run scan_ports again to re-identify. rpm=0 is the normal stop setting for targeted stirrers; brightness 0 turns selected lights off. There is no separate verified global emergency-stop or reset command. External cooling is outside MCP; never claim thermal safety from a register readback. Unbind/uninstall/close does NOT stop the instrument. Report errors faithfully and stop dependent steps after isError=true.

JOURNAL: For actual lab records, this server automatically appends durable local JSONL events for MCP tool calls (UTC timestamp, session elapsed time, tool arguments, result/isError, duration, plus per-action timestamps where returned). Use read_journal to retrieve recent events or page backwards; append_journal_note writes a free-text note/tags from the agent that does NOT touch hardware. Agents decide their own notebook format; this is the raw instrument interaction record, not a certified ELN. It cannot see changes made outside this MCP process. Time basis: UTC RFC3339 ts_utc; use monotonic session_elapsed_ms/duration_ms for durations. Never treat notes as verified hardware facts.

VERSION / UPDATE (INFORMATIONAL ONLY): get_version_info returns current_version, cached latest_version, update_available, check_status, checked_at and update_message. At startup the server starts one background check of the GitHub Releases API with a 2.5 s timeout; it never blocks startup or tool calls, and failures/offline are silently represented as check_status=unavailable, not as errors. If a newer release is known, one brief update notice (update_available=true, latest_version, current_version, update_message) may be attached ONCE per server session to a successful tool response. This is information only: never download, install, replace, restart, or interrupt any experiment or hardware operation because of an update; do not retry or change a write because of it. If convenient, tell the user they can rerun the latest installation command and restart the client. Network unavailability or no update means no notice is shown. Use one_shot semantics; there is no update-related serial I/O."""


def configure(operations: LF24Operations, settings: Settings):
    global _ops, _settings, _journal, _session_id, _session_started_mono_ns, _version_checker
    _ops = operations
    _settings = settings
    _journal = Journal(settings.state_dir)
    _session_id = new_session_id()
    _session_started_mono_ns = time.monotonic_ns()
    _version_checker = VersionChecker(current_version=CURRENT_VERSION)
    _version_checker.start()


def _tool(name, description, properties, required=None, readonly=False, destructive=False, idempotent=False, hardware=True, prefix=None):
    if prefix is None:
        prefix = "[REAL HARDWARE] " if hardware else "[LOCAL JOURNAL] "
    return types.Tool(
        name=name,
        description=prefix + description,
        inputSchema={
            "type": "object",
            "properties": properties,
            "required": required or [],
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
    device_id = {"type": "string", "minLength": 1, "maxLength": 32, "description": "Stable device_id from scan_ports, e.g. LF24-COM3. Required: there is no global current-port switch."}
    block_choice = {"anyOf": [{"type": "integer", "minimum": 1, "maximum": 6}, {"type": "string", "enum": ["all"]}], "description": "Block integer 1..6, or 'all' for all six Blocks of this device."}
    slave_choice = {"anyOf": [{"type": "integer", "minimum": 1, "maximum": 6}, {"type": "string", "enum": ["all"]}], "description": "Light Modbus slave integer 1..6 (same as Block number), or 'all'."}
    stirrer_channel = {"anyOf": [{"type": "integer", "minimum": 1, "maximum": 4}, {"type": "string", "enum": ["all"]}], "description": "Public stirrer channel 1..4 (maps hardware CH0..CH3), or 'all'."}
    light_channel = {"type": "string", "enum": ["CH1", "CH2", "CH3", "CH4", "all"], "description": "Light channel CH1..CH4, or all four channels on each selected slave."}
    light_value = {"type": "integer", "minimum": 0, "maximum": settings.max_light_raw, "description": "Raw light drive register 0 (off) .. 255 (maximum setting). Supplied power may be electrical only, not optical power/irradiance; exact customer BOM data takes precedence, otherwise do not equate values."}
    rpm = {"type": "integer", "minimum": 0, "maximum": settings.max_rpm, "description": f"Target RPM: 0 stops, or {settings.min_running_rpm}..{settings.max_rpm} inclusive. Values 1..{settings.min_running_rpm - 1} are rejected."}
    return [
        _tool("get_device_guide", "Return LF24 hardware topology, channel conventions, ranges, timing, tools, workflows, journal guidance and safety. Text-only; no serial I/O.", {}, readonly=True, idempotent=True),
        _tool(
            "get_version_info",
            "Return LF24 MCP software version and cached non-blocking update-check status: current_version, latest_version, update_available, check_status, checked_at, update_message. Read-only software metadata only; no serial access, no hardware changes, no download/install/restart. The one-shot startup check queries the GitHub Releases API with a 2.5 s timeout; failure or network unavailability is reported only as check_status=unavailable and never raises or blocks. A newer-release notice is attached at most once per server session to a successful tool response; it never interrupts or changes an experiment.",
            {},
            readonly=True, idempotent=True, hardware=False, prefix="[LOCAL INFO] ",
        ),
        _tool(
            "scan_ports",
            "List serial ports. probe=true (default) sends only read-only stirrer REQ and light Modbus 0x03 probes to every serial port, strictly identifies LF24, and auto-binds found devices by port name (COM3 -> LF24-COM3). probe=false only lists ports. No magnetic/light target is written.",
            {"probe": {"type": "boolean", "default": True, "description": "True scans and auto-binds. False lists serial ports only, sending no frames."}},
            idempotent=True,
        ),
        _tool("list_devices", "Show saved device bindings and unbound CH340 candidate ports without sending any serial command.", {}, readonly=True, idempotent=True),
        _tool("bind_device", "Manually bind one user-confirmed port after a strict read-only REQ Block 1 validation. Prefer scan_ports auto-binding; explicit device_id is still required for all hardware tools.", {"port": {"type": "string", "minLength": 1}, "name": {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_-]{0,31}$"}}, ["port"]),
        _tool("unbind_device", "Remove a saved binding. Sends no stop command; does not stop stirring or turn lights off.", {"device_id": device_id}, ["device_id"]),
        _tool("get_status", "Read all six Blocks: stirrer target/actual RPM and light register values. Read-only. Any partial/failed subsystem is returned with isError=true.", {"device_id": device_id}, ["device_id"], readonly=True, idempotent=True),
        _tool("get_stirrer", "Read stirrer target and actual RPM for one Block or all Blocks. Public channels are CH1..CH4. Any failed block makes isError=true.", {"device_id": device_id, "block": block_choice}, ["device_id"], readonly=True, idempotent=True),
        _tool("set_stirrer", "Set real magnetic stirrer target RPM for block (1..6/all), public channel (1..4/all), then verify target by strict readback. RPM is 0 (stop) or 200..3000. SET has no ACK. target_verified=true only when all requested targets read back equal. This changes physical rotation.", {"device_id": device_id, "block": block_choice, "channel": stirrer_channel, "rpm": rpm}, ["device_id", "block", "channel", "rpm"], destructive=True),
        _tool("get_lights", "Read four light registers CH1..CH4 for one slave or all six using Modbus 0x03. Raw 0..255 settings, not photometric measurement.", {"device_id": device_id, "slave": slave_choice}, ["device_id"], readonly=True, idempotent=True),
        _tool("set_lights", "Set light raw value 0..255 for selected slave(s): CH1..CH4 single channel, or channel='all' to write all four registers of each selected board to the same value. Each 0x06 write must echo exactly, then all affected registers are read back with 0x03; only register_values_verified is success. Changes physical light.", {"device_id": device_id, "slave": slave_choice, "channel": light_channel, "value": light_value}, ["device_id", "slave", "channel", "value"], destructive=True),
        _tool("set_channel", "Set one Block and public channel (1..4): first set/confirm stirrer RPM (0 or 200..3000), then only if confirmed set/confirm same-numbered light brightness. If stirrer fails lights are not written; if light fails afterwards the stirrer change remains and isError=true. Changes physical motion and light.", {"device_id": device_id, "block": {"type": "integer", "minimum": 1, "maximum": 6}, "channel": {"type": "integer", "minimum": 1, "maximum": 4}, "rpm": rpm, "brightness": light_value}, ["device_id", "block", "channel", "rpm", "brightness"], destructive=True),
        _tool("apply_all", "Set every stirrer to rpm (0 or 200..3000), confirm target, then set every light to brightness 0..255 and confirm readback. If stirrer phase fails lights are not touched; later light failure leaves stirrers applied and returns isError=true. Changes whole machine.", {"device_id": device_id, "rpm": rpm, "brightness": light_value}, ["device_id", "rpm", "brightness"], destructive=True),
        _tool(
            "read_journal",
            "Read the local append-only experiment journal: actual MCP tool calls with UTC timestamps, session elapsed time, arguments, result/isError and per-action timestamps, plus free-text agent notes. Newest events are returned in chronological order; use next_before_event_id to page backwards. Read-only: does not access serial ports. Useful for resuming after a context reset or building your own lab notebook.",
            {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20, "description": "Maximum number of events to return (newest matching events, chronological order)."},
                "before_event_id": {"type": "string", "minLength": 1, "description": "Optional cursor from next_before_event_id to fetch an older page."},
                "device_id": {"type": "string", "minLength": 1, "maxLength": 32, "description": "Optional device filter; events without a device (e.g. some notes) are omitted."},
                "include_results": {"type": "boolean", "default": True, "description": "Include the full recorded tool result payload. Set false for a lighter read."},
            },
            readonly=True, idempotent=True, hardware=False,
        ),
        _tool(
            "append_journal_note",
            "Append a free-text note to the local experiment journal for the agent's own lab record. This only writes the journal; it never touches hardware or serial and cannot change device state. Notes are self-declared, not verified device facts. Use read_journal to read them later.",
            {
                "text": {"type": "string", "minLength": 1, "maxLength": 8000, "description": "Free-form note in any language (observation, plan, conclusion, reminder)."},
                "tags": {"type": "array", "maxItems": 8, "items": {"type": "string", "minLength": 1, "maxLength": 32}, "description": "Optional short tags for later filtering by the agent."},
                "device_id": {"type": "string", "minLength": 1, "maxLength": 32, "description": "Optional related device_id."},
            },
            ["text"], hardware=False,
        ),
        # Compatibility aliases from v0.3.x. Canonical names above are preferred.
        _tool("read_stirring", "Compatibility alias for get_stirrer.", {"device_id": device_id, "block": {"type": "string", "enum": ["1", "2", "3", "4", "5", "6", "all"]}}, ["device_id", "block"], readonly=True, idempotent=True),
        _tool("read_lights", "Compatibility alias for get_lights.", {"device_id": device_id, "block": {"type": "string", "enum": ["1", "2", "3", "4", "5", "6", "all"]}}, ["device_id", "block"], readonly=True, idempotent=True),
        _tool("set_stirring", "Compatibility alias for set_stirrer using legacy hardware-style ch '0'..'3' or 'all'. Prefer set_stirrer(channel=1..4).", {"device_id": device_id, "block": {"type": "string", "enum": ["1", "2", "3", "4", "5", "6", "all"]}, "ch": {"type": "string", "enum": ["0", "1", "2", "3", "all"]}, "rpm": rpm}, ["device_id", "block", "ch", "rpm"], destructive=True),
        _tool("set_block_light", "Compatibility convenience: set all four light channels of selected Block(s) to the same raw value 0..255, with echo and 0x03 readback verification.", {"device_id": device_id, "block": {"type": "string", "enum": ["1", "2", "3", "4", "5", "6", "all"]}, "value": light_value}, ["device_id", "block", "value"], destructive=True),
    ]


APP = Server("lf24-mcp", version=CURRENT_VERSION, instructions=INSTRUCTIONS)


@APP.list_tools()
async def list_tools():
    return _tools()


def _result(payload, error=False):
    if not error and isinstance(payload, dict) and _version_checker is not None:
        notice = _version_checker.take_notice()
        if notice:
            payload = {**payload, **notice}
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False, indent=2))],
        structuredContent=payload,
        isError=error,
    )


def _choice(value):
    return "all" if value == "all" else str(value)


def _session_elapsed_ms():
    return max(0, (time.monotonic_ns() - _session_started_mono_ns) // 1_000_000)


def _error_payload(exc):
    return {"ok": False, "simulation": False, "hardware_access": True, **exc.as_dict()}


def _version_info_payload():
    if _version_checker is None:
        info = {
            "current_version": CURRENT_VERSION,
            "latest_version": None,
            "update_available": False,
            "check_status": "unavailable",
            "checked_at": None,
            "update_message": None,
            "check_source": "GitHub Releases API (latest release)",
            "check_timeout_s": None,
            "automatic_update": False,
        }
    else:
        info = _version_checker.snapshot()
    return {
        "ok": True,
        "status": "version_info",
        **info,
        "notice_policy": "At most one automatic update notice per server session; only when a newer release is already known.",
        "next_step": (
            "If update_available is true and convenient for the user, rerun the latest installation command and restart the client; "
            "never interrupt an experiment, download, install, or restart automatically."
        ),
        "hardware_access": False,
        "serial_access": False,
    }


def _dispatch(name, arguments):
    """Run one validated tool and always return (payload, is_error)."""
    if name == "get_device_guide":
        return _ops.get_device_guide(), False
    if name == "scan_ports":
        return _ops.scan_ports(arguments.get("probe", True)), False
    if name == "list_devices":
        return _ops.list_devices(), False
    if name == "bind_device":
        return _ops.bind_device(arguments["port"], arguments.get("name")), False
    if name == "unbind_device":
        return _ops.unbind_device(arguments["device_id"]), False
    if name == "get_status":
        return _ops.get_status(arguments["device_id"])
    if name in ("get_stirrer", "read_stirring"):
        return _ops.get_stirrer(arguments["device_id"], _choice(arguments.get("block", "all")))
    if name == "set_stirrer":
        return _ops.set_stirrer(arguments["device_id"], _choice(arguments["block"]), arguments["channel"], arguments["rpm"])
    if name == "set_stirring":
        return _ops.set_stirring(arguments["device_id"], arguments["block"], arguments["ch"], arguments["rpm"])
    if name in ("get_lights", "read_lights"):
        return _ops.get_lights(arguments["device_id"], _choice(arguments.get("slave", arguments.get("block", "all"))))
    if name == "set_lights":
        return _ops.set_lights(arguments["device_id"], _choice(arguments["slave"]), arguments["channel"], arguments["value"])
    if name == "set_channel":
        return _ops.set_channel(arguments["device_id"], arguments["block"], arguments["channel"], arguments["rpm"], arguments["brightness"])
    if name == "apply_all":
        return _ops.apply_all(arguments["device_id"], arguments["rpm"], arguments["brightness"])
    if name == "set_block_light":
        return _ops.set_block_light(arguments["device_id"], arguments["block"], arguments["value"])
    raise LF24Error(f"未知工具：{name}")


@APP.call_tool(validate_input=False)
async def call_tool(name, arguments):
    if _ops is None:
        raise RuntimeError("LF24 MCP operations were not configured")
    if _journal is None or _session_id is None:
        raise RuntimeError("LF24 MCP journal was not configured")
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

    if name == "get_version_info":
        return _result(_version_info_payload())
    if name == "read_journal":
        try:
            payload = _journal.read(
                limit=arguments.get("limit", 20),
                before_event_id=arguments.get("before_event_id"),
                device_id=arguments.get("device_id"),
                include_results=arguments.get("include_results", True),
            )
            return _result(payload)
        except LF24Error as exc:
            return _result(_error_payload(exc), True)
    if name == "append_journal_note":
        try:
            event = _journal.append_note(
                session_id=_session_id,
                session_elapsed_ms=_session_elapsed_ms(),
                text=arguments["text"],
                tags=arguments.get("tags"),
                device_id=arguments.get("device_id"),
            )
            return _result({
                "ok": True,
                "status": "note_recorded",
                "event": event,
                "journal_dir": str(_journal.directory),
                "note": "自由文本备注已写入日志；它没有访问硬件，也不代表设备状态已被验证。",
            })
        except LF24Error as exc:
            return _result(_error_payload(exc), True)

    started_ns = utc_now_ns()
    started_mono_ns = time.monotonic_ns()
    call_id = "call-" + secrets.token_hex(6)
    device_id = arguments.get("device_id")

    if name in WRITE_TOOLS:
        try:
            _journal.append({
                "event_id": new_event_id(started_ns),
                "ts_utc": utc_iso(started_ns),
                "ts_unix_ns": started_ns,
                "session_id": _session_id,
                "session_elapsed_ms": _session_elapsed_ms(),
                "kind": "tool_intent",
                "call_id": call_id,
                "tool": name,
                "device_id": device_id,
                "arguments": arguments,
            })
        except LF24Error as exc:
            return _result({
                "ok": False, "simulation": False, "hardware_access": True,
                "status": "journal_unavailable", "error_code": "journal_unavailable",
                "error": f"实验日志不可写，未执行该写操作：{exc}",
            }, True)

    try:
        payload, error = _dispatch(name, arguments)
    except LF24Error as exc:
        payload, error = _error_payload(exc), True
    except Exception as exc:
        payload, error = {
            "ok": False,
            "simulation": False,
            "hardware_access": True,
            "status": "error",
            "error_code": "internal_error",
            "error": str(exc),
        }, True

    finished_ns = utc_now_ns()
    duration_ms = max(0, (time.monotonic_ns() - started_mono_ns) // 1_000_000)
    if name not in EXCLUDED_AUTO_LOG:
        try:
            _journal.append({
                "event_id": new_event_id(finished_ns),
                "ts_utc": utc_iso(finished_ns),
                "ts_unix_ns": finished_ns,
                "session_id": _session_id,
                "session_elapsed_ms": _session_elapsed_ms(),
                "kind": "tool_result",
                "call_id": call_id,
                "tool": name,
                "device_id": device_id,
                "started_at_utc": utc_iso(started_ns),
                "finished_at_utc": utc_iso(finished_ns),
                "duration_ms": duration_ms,
                "ok": not error,
                "is_error": bool(error),
                "status": payload.get("status") if isinstance(payload, dict) else None,
                "result": payload,
            })
        except LF24Error as exc:
            # The hardware operation already happened; never turn a confirmed
            # result into a failure just because the local record could not be
            # appended. Surface the missing-record warning explicitly instead.
            payload = {
                **(payload if isinstance(payload, dict) else {"result": payload}),
                "journal_warning": {
                    "error_code": "journal_write_failed",
                    "error": f"设备操作已返回，但结果事件未写入实验日志：{exc}",
                },
            }
    return _result(payload, error)
