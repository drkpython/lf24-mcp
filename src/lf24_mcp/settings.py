"""Runtime configuration for the real LF24 hardware bridge."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

from .errors import InvalidRequestError

# Device rules confirmed by the LF24 owner.
MIN_RUNNING_RPM = 200
MAX_RPM = 3000
MAX_LIGHT_RAW = 255
LUX_REGISTERS = (0x0060, 0x0061, 0x0062, 0x0063)
SLAVE_MAP = (1, 2, 3, 4, 5, 6)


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


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    max_rpm: int = MAX_RPM
    min_running_rpm: int = MIN_RUNNING_RPM
    max_light_raw: int = MAX_LIGHT_RAW
    ascii_timeout_s: float = 1.5
    modbus_timeout_s: float = 0.8
    readback_delay_s: float = 0.25
    command_gap_s: float = 0.2
    lux_registers: tuple[int, ...] = LUX_REGISTERS
    slave_map: tuple[int, ...] = SLAVE_MAP

    @classmethod
    def from_env(cls):
        state = os.environ.get("LF24_STATE_DIR")
        state_dir = Path(state).expanduser() if state else Path.home() / ".lf24-mcp"
        return cls(
            state_dir=state_dir,
            ascii_timeout_s=_env_float("LF24_ASCII_TIMEOUT", cls.ascii_timeout_s, 0.1, 30.0),
            modbus_timeout_s=_env_float("LF24_MODBUS_TIMEOUT", cls.modbus_timeout_s, 0.05, 10.0),
            readback_delay_s=_env_float("LF24_READBACK_DELAY", cls.readback_delay_s, 0.0, 5.0),
        )
