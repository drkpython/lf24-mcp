"""Hardware operations with explicit confirmation states.

Nothing here retries a write whose outcome is unknown.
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
    build_modbus_write_register,
    build_stir_request_frame,
    build_stir_set_frame,
)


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
            "note": "只移除了本机绑定记录和串口句柄，没有向设备发送停止指令。",
        }

    def _read_blocks(self, bus, device_id, blocks):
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
                entry = {"block": block, "phase": "readback", **_error_details(exc)}
                errors.append(entry)
                if isinstance(exc, TransportError):
                    self.manager.invalidate(device_id, bus)
                    break
        return positions, errors, completed

    def read_stirring(self, device_id, block):
        blocks = list(BLOCKS) if block == "all" else [block]
        bus = self.manager.get_bus(device_id)
        positions, errors, completed = self._read_blocks(bus, device_id, blocks)
        base = {
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "port": bus.port,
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
        bus = self.manager.get_bus(device_id)
        requested = {"block": block, "ch": ch, "rpm": rpm}
        base = {
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "port": bus.port,
            "requested": requested,
            "sent_frame": frame.decode("ascii"),
            "command_sent": False,
            "target_verified": False,
            "actual_at_target_now": None,
            "positions": [],
            "readback_complete": False,
        }
        try:
            bus.send_ascii(frame)
        except TransportError as exc:
            self.manager.invalidate(device_id, bus)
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
        positions, errors, completed = self._read_blocks(bus, device_id, blocks)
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

    def set_block_light(self, device_id, block, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidRequestError("value 必须是整数")
        if block != "all" and block not in BLOCKS:
            raise InvalidRequestError("block 必须是 1..6 或 all")
        if not 0 <= value <= self.settings.max_light_raw:
            raise InvalidRequestError(f"灯光原始值 {value} 超出范围 0..{self.settings.max_light_raw}")
        chosen_blocks = list(BLOCKS) if block == "all" else [block]
        planned = []
        for b in chosen_blocks:
            slave = self.settings.slave_map[int(b) - 1]
            for register in self.settings.lux_registers:
                planned.append((b, slave, register))
        bus = self.manager.get_bus(device_id)
        acknowledged = []
        failure = None
        for b, slave, register in planned:
            frame = build_modbus_write_register(slave, register, value)
            item = {
                "block": b,
                "slave": slave,
                "register": f"0x{register:04X}",
                "value": value,
                "tx_hex": frame.hex(" "),
            }
            try:
                response = bus.modbus_write(frame)
                acknowledged.append({
                    **item,
                    "response_hex": response.hex(" "),
                    "acknowledged": True,
                })
            except TransportError as exc:
                self.manager.invalidate(device_id, bus)
                failure = {
                    **item,
                    "acknowledged": False,
                    **_error_details(exc),
                    "outcome_unknown": bool(exc.details.get("possibly_sent")),
                }
                break
            except LF24Error as exc:
                failure = {
                    **item,
                    "acknowledged": False,
                    **_error_details(exc),
                    "outcome_unknown": not isinstance(exc, ModbusExceptionError),
                }
                break

        expected = len(planned)
        all_acknowledged = failure is None and len(acknowledged) == expected
        payload = {
            "ok": all_acknowledged,
            "simulation": False,
            "hardware_access": True,
            "device_id": device_id,
            "port": bus.port,
            "requested": {"block": block, "value": value},
            "expected_register_writes": expected,
            "completed_register_writes": len(acknowledged),
            "status": (
                "register_writes_acknowledged" if all_acknowledged
                else "partial" if acknowledged else
                "outcome_unknown" if failure and failure.get("outcome_unknown") else "failed"
            ),
            "register_write_verified": all_acknowledged,
            "optical_output_verified": False,
            "acknowledged_writes": acknowledged,
        }
        if failure is not None:
            payload["failure"] = failure
            payload["outcome_unknown"] = bool(failure.get("outcome_unknown"))
            payload["note"] = (
                "写入没有全部得到有效确认，已停止后续寄存器写入。"
                "回显只证明 Modbus 寄存器写入被接受，不证明实际光输出；"
                "结果未知时不要自动重发，先检查设备。"
            )
            return payload, True
        payload["note"] = (
            "全部寄存器写入都收到了对应请求的 0x06 回显；这只证明协议层写入被接受，"
            "不证明实际光强、均匀性或光学稳定状态。"
        )
        return payload, False
