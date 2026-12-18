"""Hardware operations with explicit confirmation states.

Nothing here retries a write whose outcome is unknown. Each tool call opens the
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
from .protocol import (
    BLOCKS,
    STIR_CHANNELS,
    build_modbus_read_holding,
    build_modbus_write_register,
    build_stir_request_frame,
    build_stir_set_frame,
)

LIGHT_CHANNELS = ("CH1", "CH2", "CH3", "CH4")


def _error_details(exc):
    details = {key: value for key, value in getattr(exc, "details", {}).items() if key != "status"}
    return {
        "error_code": getattr(exc, "code", type(exc).__name__),
        "error": str(exc),
        **details,
    }


class LF24Operations:
    def __init__(self, manager, settings):
        self.manager = manager
        self.settings = settings

    def list_devices(self):
        state = self.manager.list_devices()
        return {
            "ok": True,
            "simulation": False,
            "hardware_access": True,
            **state,
            "note": (
                "CH340 候选端口不是 LF24 身份证明。bind_device 只应向用户明确确认的端口执行；"
                "绑定后只能操作当前指纹相符的已绑定设备。"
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
                positions.extend(parsed)
                completed.append(block)
            except LF24Error as exc:
                errors.append({"block": block, "phase": "readback", **_error_details(exc)})
        return positions, errors, completed

    def read_stirring(self, device_id, block):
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
            "positions": positions,
            "blocks_read": completed,
        }
        if errors:
            base.update({
                "ok": False,
                "status": "partial" if positions else "failed",
                "readback_complete": False,
                "errors": errors,
            })
            return base, True
        return {**base, "ok": True, "status": "read_ok", "readback_complete": True}, False

    def set_stirring(self, device_id, block, ch, rpm):
        # Validates all arguments before opening the serial port.
        frame = build_stir_set_frame(
            block, ch, rpm,
            max_rpm=self.settings.max_rpm,
            min_running_rpm=self.settings.min_running_rpm,
        )
        requested = {"block": block, "ch": ch, "rpm": rpm}
        with self.manager.open_bus(device_id) as bus:
            base = {
                "simulation": False,
                "hardware_access": True,
                "device_id": device_id,
                "port": bus.port,
                "requested": requested,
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
                }, True

            base["command_sent"] = True
            if self.settings.readback_delay_s:
                time.sleep(self.settings.readback_delay_s)
            blocks = list(BLOCKS) if block == "all" else [block]
            channels = list(STIR_CHANNELS) if ch == "all" else [ch]
            positions, errors, completed = self._read_blocks(bus, blocks)
        targeted = [position for position in positions if position["ch"] in channels]
        expected_count = len(blocks) * len(channels)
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
            return base, True
        base.update({
            "ok": False,
            "status": "sent_unverified",
            "note": "命令已写出，但目标回读不完整或失败，目标值尚未确认。停止后续依赖步骤，可用 read_stirring 重试读取（只读）。",
        })
        return base, True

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
                })
            except LF24Error as exc:
                errors.append({"block": block, "slave": slave, "phase": "light_readback", **_error_details(exc)})
        return readings, errors

    def read_lights(self, device_id, block):
        if block != "all" and block not in BLOCKS:
            raise InvalidRequestError("block 必须是 1..6 或 all")
        blocks = list(BLOCKS) if block == "all" else [block]
        with self.manager.open_bus(device_id) as bus:
            port = bus.port
            readings, errors = self._read_lights_blocks(bus, blocks)
        payload = {
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "port": port,
            "requested_block": block,
            "blocks": readings,
            "note": "这是 Modbus 保持寄存器回读值（0–255 原始设定），不是光强计测量值。",
        }
        if errors:
            payload.update({
                "ok": False,
                "status": "partial" if readings else "failed",
                "readback_complete": False,
                "errors": errors,
            })
            return payload, True
        return {**payload, "ok": True, "status": "read_ok", "readback_complete": True, "errors": []}, False

    def set_lights(self, device_id, block, channel, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidRequestError("value 必须是整数")
        if block != "all" and block not in BLOCKS:
            raise InvalidRequestError("block 必须是 1..6 或 all")
        if channel not in (*LIGHT_CHANNELS, "all"):
            raise InvalidRequestError("channel 必须是 CH1、CH2、CH3、CH4 或 all")
        if not 0 <= value <= self.settings.max_light_raw:
            raise InvalidRequestError(f"灯光原始值 {value} 超出范围 0..{self.settings.max_light_raw}")
        chosen_blocks = list(BLOCKS) if block == "all" else [block]
        chosen_channels = list(LIGHT_CHANNELS) if channel == "all" else [channel]
        planned = []
        for b in chosen_blocks:
            slave = self.settings.slave_map[int(b) - 1]
            for channel_name in chosen_channels:
                register = self.settings.lux_registers[LIGHT_CHANNELS.index(channel_name)]
                planned.append((b, slave, channel_name, register))

        with self.manager.open_bus(device_id) as bus:
            port = bus.port
            acknowledged = []
            failure = None
            for b, slave, channel_name, register in planned:
                frame = build_modbus_write_register(slave, register, value)
                item = {
                    "block": b,
                    "slave": slave,
                    "channel": channel_name,
                    "register": f"0x{register:04X}",
                    "value": value,
                    "tx_hex": frame.hex(" "),
                }
                try:
                    response = bus.modbus_write(frame)
                    acknowledged.append({**item, "response_hex": response.hex(" "), "echo_confirmed": True})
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
                "requested": {"block": block, "channel": channel, "value": value},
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
                })
                return payload, True

            # Engineer's device supports Modbus 0x03: read back all four light
            # registers on each affected board and compare only the registers
            # this call wrote.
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
            return payload, True
        payload.update({
            "ok": False,
            "status": "readback_failed",
            "note": "寄存器写入得到回显，但读回未完成或缺失，设定值尚未确认；不要自动重发写入。",
        })
        return payload, True

    def set_block_light(self, device_id, block, value):
        """Compatibility convenience: set CH1..CH4 of the whole selected Block(s) to one value."""
        return self.set_lights(device_id, block, "all", value)
