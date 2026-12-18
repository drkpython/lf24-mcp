"""Runtime configuration and conservative software guardrails."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from .errors import InvalidRequestError


def _env_int(name, default, low, high):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw, 0)
    except ValueError as exc:
        raise InvalidRequestError(f"{name} 必须是整数") from exc
    if not low <= value <= high:
        raise InvalidRequestError(f"{name} 必须在 {low}..{high} 之间")
    return value


def _env_float(name, default, low, high):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise InvalidRequestError(f"{name} 必须是数字") from exc
    if not low <= value <= high:
        raise InvalidRequestError(f"{name} 必须在 {low}..{high} 之间")
    return value


def _env_list(name, default, parser):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return tuple(default)
    try:
        return tuple(parser(item.strip()) for item in raw.split(","))
    except ValueError as exc:
        raise InvalidRequestError(f"{name} 格式不正确") from exc


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    max_rpm: int = 2000
    max_light_raw: int = 150
    ascii_timeout_s: float = 1.0
    modbus_timeout_s: float = 0.5
    readback_delay_s: float = 0.05
    lux_registers: tuple[int, ...] = (0x0060, 0x0061, 0x0062, 0x0063)
    slave_map: tuple[int, ...] = (1, 2, 3, 4, 5, 6)

    @classmethod
    def from_env(cls):
        state = os.environ.get("LF24_STATE_DIR")
        state_dir = Path(state).expanduser() if state else Path.home() / ".lf24-mcp"
        regs = _env_list("LF24_LUX_REGISTERS", cls.lux_registers, lambda v: int(v, 0))
        slaves = _env_list("LF24_SLAVE_MAP", cls.slave_map, lambda v: int(v))
        if len(regs) != 4 or len(set(regs)) != 4 or any(not 0 <= r <= 0xFFFF for r in regs):
            raise InvalidRequestError("LF24_LUX_REGISTERS 必须给出 4 个互不相同的合法寄存器地址")
        if len(slaves) != 6 or len(set(slaves)) != 6 or any(not 1 <= s <= 247 for s in slaves):
            raise InvalidRequestError("LF24_SLAVE_MAP 必须给出 6 个互不相同的 Modbus 从站地址 1..247")
        return cls(
            state_dir=state_dir,
            max_rpm=_env_int("LF24_MAX_RPM", cls.max_rpm, 0, 0x7FFFFFFF),
            max_light_raw=_env_int("LF24_MAX_LIGHT", cls.max_light_raw, 0, 0xFFFF),
            ascii_timeout_s=_env_float("LF24_ASCII_TIMEOUT", cls.ascii_timeout_s, 0.1, 30.0),
            modbus_timeout_s=_env_float("LF24_MODBUS_TIMEOUT", cls.modbus_timeout_s, 0.05, 10.0),
            readback_delay_s=_env_float("LF24_READBACK_DELAY", cls.readback_delay_s, 0.0, 5.0),
            lux_registers=regs,
            slave_map=slaves,
        )
