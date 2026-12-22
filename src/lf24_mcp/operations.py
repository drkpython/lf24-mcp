"""Hardware operations with explicit confirmation states.

Nothing here retries a write whose outcome is unknown. Each operation opens the
bound serial port, finishes its transaction, and closes it again.
"""
from __future__ import annotations

import time

from .errors import (
    InvalidRequestError,
    LF24Error,
    ModbusExceptionError,
    TransportError,
)
from .hints import (
    LIGHT_READBACK_MISMATCH_HINT,
    LIGHT_READBACK_MISMATCH_NEXT_STEP,
    TARGET_MISMATCH_HINT,
    TARGET_MISMATCH_NEXT_STEP,
    contention_guide,
    error_hint_fields,
    errors_hint_fields,
)
from .journal import utc_iso, utc_now_ns
from .protocol import (
    BLOCKS,
    STIR_CHANNELS,
    build_modbus_read_holding,
    build_modbus_write_register,
    build_stir_request_frame,
    build_stir_set_frame,
)
from .version_check import CURRENT_VERSION

LIGHT_CHANNELS = ("CH1", "CH2", "CH3", "CH4")


def _error_details(exc):
    details = {key: value for key, value in getattr(exc, "details", {}).items() if key != "status"}
    result = {
        "error_code": getattr(exc, "code", type(exc).__name__),
        "error": str(exc),
        **details,
    }
    for key, value in error_hint_fields(exc).items():
        result.setdefault(key, value)
    return result


def _external_positions(raw_positions):
    """Map raw stirrer CH0..CH3 replies to the public CH1..CH4 labels."""
    output = []
    for position in raw_positions:
        item = {
            "block": position["block"],
            "channel": f"CH{int(position['ch']) + 1}",
            "target_rpm": position["target_rpm"],
            "actual_rpm": position["actual_rpm"],
        }
        if position.get("observed_at_utc"):
            item["observed_at_utc"] = position["observed_at_utc"]
        output.append(item)
    return output


class LF24Operations:
    def __init__(self, manager, settings):
        self.manager = manager
        self.settings = settings

    def get_device_guide(self):
        return {
            "ok": True,
            "device": "LF24 parallel photochemical reactor",
            "current_version": CURRENT_VERSION,
            "topology": (
                "6 Blocks (1-6). Each Block has one magnetic stirrer board and one light control board. "
                "All MCP-visible channels are named CH1-CH4. Light slave number equals Block number."
            ),
            "channels": (
                "Stirrer CJ wire replies use hardware CH0-CH3; the server converts to/from public CH1-CH4 "
                "(MCP CH1 = hardware CH0, ..., MCP CH4 = hardware CH3). Stirrer tools take numeric channel 1-4 "
                "or 'all'; light tools take 'CH1'..'CH4' or 'all'."
            ),
            "ranges": {
                "rpm": "0 (off) or 200-3000 inclusive; values 1-199 and above 3000 are rejected",
                "light_raw": "0-255; 0 off, 255 full drive setting. Supplied power data may be electrical power only (e.g. 5 W / 5000 mW class per source, exact value per customer BOM), not optical power or irradiance; do not convert electrical power to optical output. A spoken percentage/half brightness is an approximate electrical-drive/raw-setting fraction unless the customer BOM provides calibration; do not hard-code a physical equivalence.",
            },
            "timing": "At least 200 ms between consecutive serial commands; the server enforces this.",
            "ports": (
                "scan_ports sends only read-only probes to serial ports, identifies LF24 by a strict stirrer reply, "
                "and auto-binds it as LF24-<port-name> (for example COM3 -> LF24-COM3). "
                "Every device operation takes an explicit device_id; there is no global current-port switch."
            ),
            "tools": {
                "scan_ports": "List serial ports, probe read-only, identify and auto-bind LF24 devices by COM/port name.",
                "list_devices": "Show saved bindings without active probing.",
                "bind_device": "Manually bind a user-confirmed port after strict read-only validation.",
                "unbind_device": "Remove a local binding; no stop command is sent.",
                "get_status": "Read all six Blocks: stirrer target/actual RPM and all light register values.",
                "get_version_info": "Read LF24 MCP software version and cached update-check status. No serial access; never auto-updates.",
                "get_stirrer": "Read stirrer channels for one Block or all Blocks.",
                "set_stirrer": "Set stirrer target RPM with numeric channel 1-4 or all, then read back target value.",
                "get_lights": "Read four light registers per Block/slave.",
                "set_lights": "Set one light channel CH1..CH4, or all four channels on selected Blocks.",
                "set_channel": "Set one Block/channel stirrer target, confirm it, then set same-numbered light and confirm it.",
                "apply_all": "Set all stirrers, confirm target, then set all lights and confirm readback.",
                "read_journal": "Read the append-only local experiment journal: actual MCP tool calls with timestamps/arguments/results and agent notes. Page backwards with before_event_id.",
                "append_journal_note": "Append a free-text note/tags to the local journal for the agent's own notebook. Does not touch hardware. Notes are self-declared.",
            },
            "workflows": [
                "read_journal(limit=20) to recover recent actual actions/notes after a context reset; append_journal_note(...) for your own observation or plan.",
                "get_version_info() to check current_version, cached latest_version and update_available; an update notice is informational and must never interrupt hardware work.",
                "scan_ports(probe=true) to find and auto-bind real LF24 devices.",
                "get_status(device_id='LF24-COM3') for a read-only snapshot.",
                "set_stirrer(device_id='LF24-COM3', block='1', channel=2, rpm=800).",
                "set_lights(device_id='LF24-COM3', slave='1', channel='CH2', value=150).",
                "set_channel(device_id='LF24-COM3', block=1, channel=2, rpm=800, brightness=150).",
                "apply_all(device_id='LF24-COM3', rpm=800, brightness=150).",
            ],
            "planning_boundary": (
                "The server does not read papers, validate DOI/PMID, plan experiments, or measure optical/reaction results. "
                "The agent must separate directly controllable and read-back conditions, approximations, and unavailable/unverified conditions "
                "(e.g. wavelength/spectrum, calibrated optical power/irradiance, timed profiles, temperature, external chiller status, reaction outcome), ask the user to choose, "
                "and never call partial mechanical or raw-light execution full literature replication or an unmanned autonomous closed loop. "
                "Use only the customer-specific BOM/configuration for that exact instrument when supplied; otherwise mark unknown. "
                "High-power setups may need an external chiller that MCP cannot control or verify; the operator must confirm cooling readiness. "
                "Use one order everywhere: stirrers set and confirmed first, then lights set and confirmed; there is no special lights-off-first ordering rule."
            ),
            "workflow_reference": "AGENT_WORKFLOW.md",
            "getrpm_contention": contention_guide(),
            "journal": {
                "directory": str(self.settings.state_dir / "journal"),
                "format": "append-only JSONL grouped by UTC date; read with read_journal",
                "time_basis": "ts_utc UTC RFC3339; session_elapsed_ms/duration_ms from monotonic clock",
                "limit": "Records MCP tool calls and agent notes only; not a certified ELN and cannot see changes made outside this MCP process.",
            },
            "version_info": {
                "tool": "get_version_info",
                "check_mode": "one non-blocking background GitHub Releases API check at server startup; timeout 2.5 s; failure silently unavailable",
                "notice_policy": "at most one optional update notice per server session, only when a newer release is known and only on a successful tool response",
                "automatic_update": False,
                "note": "Version information is software-only; it never changes serial I/O, hardware targets, timings, or retry behavior.",
            },
            "safety": (
                "Stirrer RPM and light brightness change physical motion/output immediately. Confirm targets with the user. "
                "Never auto-retry a write with unknown outcome. A register readback is not a photometric measurement. "
                "External cooling is outside MCP; never claim thermal safety from a register readback. "
                "Touchscreen GetRPM may poll the same serial link; follow getrpm_contention before interpreting read anomalies or writing. "
                "Unbind, close and uninstall do not stop the instrument."
            ),
        }

    def list_devices(self):
        state = self.manager.list_devices()
        return {
            "ok": True,
            "simulation": False,
            "hardware_access": True,
            **state,
            "note": "list_devices 不发送探针；要自动发现并绑定 LF24，请调用 scan_ports。",
        }

    def scan_ports(self, probe=True):
        if not isinstance(probe, bool):
            raise InvalidRequestError("probe 必须是布尔值")
        state = self.manager.scan_ports(probe=probe)
        return {
            "ok": True,
            "simulation": False,
            "hardware_access": True,
            "status": "scanned" if probe else "listed",
            "probe": probe,
            **state,
            "note": (
                "只发送只读 REQ/Modbus 0x03 探测。严格磁搅回包识别为 LF24 后按端口名自动绑定，例如 LF24-COM3。"
                "仅返回通用 Modbus 数据不能证明是 LF24，不会自动绑定。"
            ),
        }

    def bind_device(self, port, name=None):
        bound = self.manager.bind_device(port, name)
        return {
            "ok": True,
            "status": "bound",
            "simulation": False,
            "hardware_access": True,
            **bound,
            "note": "已通过只读 REQ 验证 Block 1 的严格回包。绑定完成，没有写入磁搅目标或灯光。",
        }

    def unbind_device(self, device_id):
        removed = self.manager.unbind_device(device_id)
        return {
            "ok": True,
            "status": "unbound",
            "simulation": False,
            "hardware_access": True,
            **removed,
            "note": "只移除了本机绑定记录。该操作没有向设备发送停止指令，正在运行的磁搅或灯光不会被关闭。",
        }

    def _read_blocks(self, bus, blocks):
        positions = []
        errors = []
        completed = []
        for block in blocks:
            try:
                frame = build_stir_request_frame(block)
                parsed = bus.request_ascii(frame, block)
                observed_at = utc_iso()
                for position in parsed:
                    position["observed_at_utc"] = observed_at
                positions.extend(parsed)
                completed.append(block)
            except LF24Error as exc:
                errors.append({"block": block, "phase": "readback", **_error_details(exc)})
        return positions, errors, completed

    def get_stirrer(self, device_id, block="all"):
        blocks = list(BLOCKS) if block == "all" else [block]
        ports = {}
        with self.manager.open_bus(device_id) as bus:
            ports["port"] = bus.port
            positions, errors, completed = self._read_blocks(bus, blocks)
        base = {
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "port": ports["port"],
            "requested_block": block,
            "positions": _external_positions(positions),
            "blocks_read": completed,
        }
        if errors:
            base.update({
                "ok": False,
                "status": "partial" if positions else "failed",
                "readback_complete": False,
                "errors": errors,
                **errors_hint_fields(errors, partial_read=bool(positions)),
            })
            return base, True
        return {**base, "ok": True, "status": "read_ok", "readback_complete": True}, False

    # Compatibility name used by v0.3.x.
    def read_stirring(self, device_id, block):
        return self.get_stirrer(device_id, block)

    def set_stirrer(self, device_id, block, channel, rpm):
        if channel == "all":
            raw_channel = "all"
            requested_channels = [f"CH{n}" for n in range(1, 5)]
        elif isinstance(channel, int) and not isinstance(channel, bool) and 1 <= channel <= 4:
            raw_channel = str(channel - 1)
            requested_channels = [f"CH{channel}"]
        else:
            raise InvalidRequestError("磁搅 channel 必须是整数 1..4 或 'all'")
        # Validates all arguments before opening the serial port.
        frame = build_stir_set_frame(
            block, raw_channel, rpm,
            max_rpm=self.settings.max_rpm,
            min_running_rpm=self.settings.min_running_rpm,
        )
        requested = {"block": block, "channel": channel, "rpm": rpm}
        with self.manager.open_bus(device_id) as bus:
            base = {
                "simulation": False,
                "hardware_access": True,
                "device_id": device_id,
                "port": bus.port,
                "requested": requested,
                "hardware_frame_channel": raw_channel,
                "sent_frame": frame.decode("ascii"),
                "wire_bytes_hex": (frame + b"\r\n").hex(" "),
                "command_sent": False,
                "target_verified": False,
                "actual_at_target_now": None,
                "positions": [],
                "readback_complete": False,
            }
            try:
                bus.send_ascii(frame)
            except TransportError as exc:
                possibly_sent = bool(exc.details.get("possibly_sent"))
                return {
                    **base,
                    "ok": False,
                    "status": "outcome_unknown" if possibly_sent else "send_failed",
                    "command_sent": None if possibly_sent else False,
                    "error_code": exc.code,
                    "error": str(exc),
                    "note": "串口写入异常。结果未知时不要自动重发写命令；先重新读取设备状态。",
                    **error_hint_fields(exc),
                }, True

            base["command_sent"] = True
            base["sent_at_utc"] = utc_iso()
            if self.settings.readback_delay_s:
                time.sleep(self.settings.readback_delay_s)
            blocks = list(BLOCKS) if block == "all" else [block]
            raw_positions, errors, completed = self._read_blocks(bus, blocks)
        positions = _external_positions(raw_positions)
        targeted = [position for position in positions if position["channel"] in requested_channels]
        expected_count = len(blocks) * len(requested_channels)
        mismatches = [position for position in targeted if position["target_rpm"] != rpm]
        complete = not errors and len(targeted) == expected_count
        base.update({
            "positions": targeted,
            "blocks_read": completed,
            "expected_target_count": expected_count,
            "target_count_read": len(targeted),
            "target_mismatches": mismatches,
            "readback_complete": complete,
            "target_verified": complete and not mismatches,
            "actual_at_target_now": (
                all(position["actual_rpm"] == rpm for position in targeted) if complete else None
            ),
        })
        if errors:
            base["errors"] = errors
        if complete and not mismatches:
            return {**base, "ok": True, "status": "target_verified"}, False
        if mismatches:
            base.update({
                "ok": False,
                "status": "target_mismatch",
                "note": "设备目标值与请求不一致；不要假定设置成功，不要自动重发，先读取并检查设备状态。",
            })
            if errors:
                base.update(errors_hint_fields(errors, partial_read=bool(targeted)))
            else:
                base.update({"hint": TARGET_MISMATCH_HINT, "next_step": TARGET_MISMATCH_NEXT_STEP})
            return base, True
        hint_fields = errors_hint_fields(errors, partial_read=bool(targeted))
        base.update({
            "ok": False,
            "status": "sent_unverified",
            "note": "命令已写出，但目标回读不完整或失败，目标值尚未确认。停止后续依赖步骤，可用 get_stirrer 重试读取（只读）。",
            **hint_fields,
        })
        return base, True

    def set_stirring(self, device_id, block, ch, rpm):
        """Compatibility alias for v0.3.x: ch is hardware-style '0'..'3' or 'all'."""
        if ch == "all":
            channel = "all"
        elif isinstance(ch, str) and ch in STIR_CHANNELS:
            channel = int(ch) + 1
        else:
            raise InvalidRequestError("兼容入口 set_stirring 的 ch 必须是 '0'..'3' 或 'all'；新调用请用 set_stirrer(channel=1..4)")
        return self.set_stirrer(device_id, block, channel, rpm)

    def _read_lights_blocks(self, bus, blocks):
        readings = []
        errors = []
        for block in blocks:
            slave = self.settings.slave_map[int(block) - 1]
            frame = build_modbus_read_holding(slave, self.settings.lux_registers[0], len(self.settings.lux_registers))
            try:
                values = bus.modbus_read_holding(frame, len(self.settings.lux_registers))
                readings.append({
                    "block": block,
                    "slave": slave,
                    "channels": dict(zip(LIGHT_CHANNELS, values)),
                    "readback_ok": True,
                    "observed_at_utc": utc_iso(),
                })
            except LF24Error as exc:
                errors.append({"block": block, "slave": slave, "phase": "light_readback", **_error_details(exc)})
        return readings, errors

    def get_lights(self, device_id, slave="all"):
        if slave != "all" and slave not in BLOCKS:
            raise InvalidRequestError("slave 必须是 1..6 或 all")
        blocks = list(BLOCKS) if slave == "all" else [slave]
        with self.manager.open_bus(device_id) as bus:
            port = bus.port
            readings, errors = self._read_lights_blocks(bus, blocks)
        payload = {
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "port": port,
            "requested_slave": slave,
            "blocks": readings,
            "note": "这是 Modbus 保持寄存器回读值（0–255 原始设定），不是光强计测量值。",
        }
        if errors:
            payload.update({
                "ok": False,
                "status": "partial" if readings else "failed",
                "readback_complete": False,
                "errors": errors,
                **errors_hint_fields(errors, partial_read=bool(readings)),
            })
            return payload, True
        return {**payload, "ok": True, "status": "read_ok", "readback_complete": True, "errors": []}, False

    # Compatibility name used by v0.3.x.
    def read_lights(self, device_id, block):
        return self.get_lights(device_id, block)

    def set_lights(self, device_id, slave, channel, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidRequestError("value 必须是整数")
        if slave != "all" and slave not in BLOCKS:
            raise InvalidRequestError("slave 必须是 1..6 或 all")
        if channel not in (*LIGHT_CHANNELS, "all"):
            raise InvalidRequestError("channel 必须是 CH1、CH2、CH3、CH4 或 all")
        if not 0 <= value <= self.settings.max_light_raw:
            raise InvalidRequestError(f"灯光原始值 {value} 超出范围 0..{self.settings.max_light_raw}")
        chosen_blocks = list(BLOCKS) if slave == "all" else [slave]
        chosen_channels = list(LIGHT_CHANNELS) if channel == "all" else [channel]
        planned = []
        for b in chosen_blocks:
            slave_number = self.settings.slave_map[int(b) - 1]
            for channel_name in chosen_channels:
                register = self.settings.lux_registers[LIGHT_CHANNELS.index(channel_name)]
                planned.append((b, slave_number, channel_name, register))

        with self.manager.open_bus(device_id) as bus:
            port = bus.port
            acknowledged = []
            failure = None
            for b, slave_number, channel_name, register in planned:
                frame = build_modbus_write_register(slave_number, register, value)
                item = {
                    "block": b,
                    "slave": slave_number,
                    "channel": channel_name,
                    "register": f"0x{register:04X}",
                    "value": value,
                    "tx_hex": frame.hex(" "),
                    "attempted_at_utc": utc_iso(),
                }
                try:
                    sent_ns = utc_now_ns()
                    response = bus.modbus_write(frame)
                    echo_ns = utc_now_ns()
                    acknowledged.append({
                        **item,
                        "sent_at_utc": utc_iso(sent_ns),
                        "echo_at_utc": utc_iso(echo_ns),
                        "response_hex": response.hex(" "),
                        "echo_confirmed": True,
                    })
                except TransportError as exc:
                    failure = {
                        **item,
                        "echo_confirmed": False,
                        **_error_details(exc),
                        "outcome_unknown": bool(exc.details.get("possibly_sent")),
                    }
                    break
                except LF24Error as exc:
                    failure = {
                        **item,
                        "echo_confirmed": False,
                        **_error_details(exc),
                        "outcome_unknown": not isinstance(exc, ModbusExceptionError),
                    }
                    break

            expected = len(planned)
            all_echo = failure is None and len(acknowledged) == expected
            payload = {
                "ok": False,
                "simulation": False,
                "hardware_access": True,
                "device_id": device_id,
                "port": port,
                "requested": {"slave": slave, "channel": channel, "value": value},
                "expected_register_writes": expected,
                "completed_register_writes": len(acknowledged),
                "register_write_verified": all_echo,
                "register_readback_verified": False,
                "optical_output_verified": False,
                "acknowledged_writes": acknowledged,
                "readback": [],
            }
            if failure is not None:
                payload.update({
                    "status": (
                        "partial" if acknowledged else
                        "outcome_unknown" if failure.get("outcome_unknown") else "failed"
                    ),
                    "failure": failure,
                    "outcome_unknown": bool(failure.get("outcome_unknown")),
                    "note": (
                        "写入没有全部得到有效回显，已停止后续寄存器写入。"
                        "结果未知时不要自动重发，先检查设备；回显不等于实际光输出。"
                    ),
                    **error_hint_fields(failure),
                })
                return payload, True

            readings, readback_errors = self._read_lights_blocks(bus, chosen_blocks)

        by_block = {entry["block"]: entry["channels"] for entry in readings if entry.get("readback_ok")}
        mismatches = []
        for entry in acknowledged:
            actual = by_block.get(entry["block"], {}).get(entry["channel"])
            if actual is not None and actual != value:
                mismatches.append({
                    "block": entry["block"], "slave": entry["slave"],
                    "channel": entry["channel"], "expected": value, "readback": actual,
                })
        payload["readback"] = readings
        if readback_errors:
            payload["readback_errors"] = readback_errors
            payload.update(errors_hint_fields(readback_errors, partial_read=bool(readings)))
        if mismatches:
            payload["readback_mismatches"] = mismatches
        verified = (
            not readback_errors
            and not mismatches
            and len(readings) == len(chosen_blocks)
            and all(entry["channel"] in by_block.get(entry["block"], {}) for entry in acknowledged)
        )
        payload["register_readback_verified"] = verified
        if verified:
            payload.update({
                "ok": True,
                "status": "register_values_verified",
                "note": "写入均得到精确回显，并用 Modbus 0x03 回读确认目标寄存器值。仍只是寄存器值，不是实际光输出测量。",
            })
            return payload, False
        if mismatches:
            payload.update({
                "ok": False,
                "status": "readback_mismatch",
                "note": "写入回显成功，但 Modbus 0x03 回读与设定值不一致；不要假定灯光已按要求生效。",
            })
            if not readback_errors:
                payload.update({
                    "hint": LIGHT_READBACK_MISMATCH_HINT,
                    "next_step": LIGHT_READBACK_MISMATCH_NEXT_STEP,
                })
            return payload, True
        payload.update({
            "ok": False,
            "status": "readback_failed",
            "note": "寄存器写入得到回显，但读回未完成或缺失，设定值尚未确认；不要自动重发写入。",
        })
        return payload, True

    def set_block_light(self, device_id, block, value):
        """Compatibility convenience: all four light channels of selected Block(s)."""
        return self.set_lights(device_id, block, "all", value)

    def get_status(self, device_id):
        parts = {}
        try:
            parts["stirrer"], stir_error = self.get_stirrer(device_id, "all")
        except LF24Error as exc:
            parts["stirrer"] = {"ok": False, **exc.as_dict()}
            stir_error = True
        try:
            parts["lights"], light_error = self.get_lights(device_id, "all")
        except LF24Error as exc:
            parts["lights"] = {"ok": False, **exc.as_dict()}
            light_error = True
        ok = not stir_error and not light_error
        result = {
            "ok": ok,
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "status": "read_ok" if ok else ("partial" if ok is False and (not stir_error or not light_error) else "failed"),
            "stirrer": parts["stirrer"],
            "lights": parts["lights"],
        }
        if not ok:
            for part in (parts["stirrer"], parts["lights"]):
                if part.get("hint"):
                    result["hint"] = part["hint"]
                    if part.get("next_step"):
                        result["next_step"] = part["next_step"]
                    break
        return result, not ok

    @staticmethod
    def _validate_brightness(value, settings):
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidRequestError("brightness 必须是整数")
        if not 0 <= value <= settings.max_light_raw:
            raise InvalidRequestError(f"brightness 超出范围 0..{settings.max_light_raw}")

    def set_channel(self, device_id, block, channel, rpm, brightness):
        if isinstance(block, bool) or not isinstance(block, int) or block not in range(1, 7):
            raise InvalidRequestError("block 必须是整数 1..6")
        if isinstance(channel, bool) or not isinstance(channel, int) or channel not in range(1, 5):
            raise InvalidRequestError("channel 必须是整数 1..4")
        self._validate_brightness(brightness, self.settings)
        # Validate RPM before any hardware change.
        build_stir_set_frame(str(block), str(channel - 1), rpm, max_rpm=self.settings.max_rpm, min_running_rpm=self.settings.min_running_rpm)
        stir, stir_error = self.set_stirrer(device_id, str(block), channel, rpm)
        if stir_error:
            hint_fields = {}
            if stir.get("hint"):
                hint_fields["hint"] = stir["hint"]
            if stir.get("next_step"):
                hint_fields["next_step"] = stir["next_step"]
            return {
                "ok": False,
                "status": "stirrer_not_verified",
                "device_id": device_id,
                "block": str(block),
                "channel": f"CH{channel}",
                "stirrer": stir,
                "lights": None,
                "light_attempted": False,
                "note": "磁搅目标未确认，未写入灯光。不要假定任何一步成功；按磁搅结果处理。",
                **hint_fields,
            }, True
        try:
            light, light_error = self.set_lights(device_id, str(block), f"CH{channel}", brightness)
        except LF24Error as exc:
            light, light_error = {"ok": False, **exc.as_dict()}, True
        payload = {
            "ok": not light_error,
            "status": "channel_verified" if not light_error else "light_failed_after_stirrer",
            "device_id": device_id,
            "block": str(block),
            "channel": f"CH{channel}",
            "stirrer": stir,
            "lights": light,
            "light_attempted": True,
            "note": (
                "磁搅目标已由回读确认，随后同 Block 同编号灯光写入并回读确认。"
                if not light_error else
                "磁搅已设定并确认，但随后灯光写入或回读未确认；磁搅状态不会回滚。"
            ),
        }
        if light_error and light.get("hint"):
            payload["hint"] = light["hint"]
            if light.get("next_step"):
                payload["next_step"] = light["next_step"]
        return payload, light_error

    def apply_all(self, device_id, rpm, brightness):
        self._validate_brightness(brightness, self.settings)
        build_stir_set_frame("all", "all", rpm, max_rpm=self.settings.max_rpm, min_running_rpm=self.settings.min_running_rpm)
        stir, stir_error = self.set_stirrer(device_id, "all", "all", rpm)
        if stir_error:
            hint_fields = {}
            if stir.get("hint"):
                hint_fields["hint"] = stir["hint"]
            if stir.get("next_step"):
                hint_fields["next_step"] = stir["next_step"]
            return {
                "ok": False,
                "status": "stirrers_not_verified",
                "device_id": device_id,
                "stirrer": stir,
                "lights": None,
                "light_attempted": False,
                "note": "磁搅目标未全部确认，未写入任何灯光。不要把整机任务当作成功。",
                **hint_fields,
            }, True
        try:
            light, light_error = self.set_lights(device_id, "all", "all", brightness)
        except LF24Error as exc:
            light, light_error = {"ok": False, **exc.as_dict()}, True
        payload = {
            "ok": not light_error,
            "status": "machine_verified" if not light_error else "lights_failed_after_stirrers",
            "device_id": device_id,
            "stirrer": stir,
            "lights": light,
            "light_attempted": True,
            "note": (
                "全部磁搅目标已确认，随后全部灯光写入并回读确认。"
                if not light_error else
                "全部磁搅已设定并确认，但灯光写入或回读未确认；磁搅状态不会回滚。"
            ),
        }
        if light_error and light.get("hint"):
            payload["hint"] = light["hint"]
            if light.get("next_step"):
                payload["next_step"] = light["next_step"]
        return payload, light_error
