"""Pure LF24 wire formats. No serial I/O and no hidden device assumptions."""
from __future__ import annotations

import re
import struct

from .errors import (
    ChecksumError,
    FrameError,
    InvalidRequestError,
    ModbusEchoError,
    ModbusExceptionError,
)

BLOCKS = ("1", "2", "3", "4", "5", "6")
STIR_CHANNELS = ("0", "1", "2", "3")
BAUDRATE = 115200
CH340_VID = 0x1A86
FRAME_PREFIX = b"7E:"
FRAME_SUFFIX = b":E8"
_DECIMAL = re.compile(r"^[0-9]+$")


def _check_block(block, allow_all=False):
    valid = (*BLOCKS, "all") if allow_all else BLOCKS
    if block not in valid:
        raise InvalidRequestError("block 必须是 1..6" + (" 或 all" if allow_all else ""))


def _check_ch(ch, allow_all=False):
    valid = (*STIR_CHANNELS, "all") if allow_all else STIR_CHANNELS
    if ch not in valid:
        raise InvalidRequestError("ch 必须是 0..3" + (" 或 all" if allow_all else ""))


def _check_rpm(rpm, min_running_rpm, max_rpm):
    if isinstance(rpm, bool) or not isinstance(rpm, int):
        raise InvalidRequestError("rpm 必须是整数")
    if rpm != 0 and not min_running_rpm <= rpm <= max_rpm:
        raise InvalidRequestError(f"rpm={rpm} 不合法：0 为停机，运行范围是 {min_running_rpm}..{max_rpm} RPM（含端点）。")


def build_stir_set_frame(block, ch, rpm, max_rpm=3000, min_running_rpm=200):
    """Return one confirmed ASCII SET frame, including the all/all broadcast."""
    _check_block(block, allow_all=True)
    _check_ch(ch, allow_all=True)
    _check_rpm(rpm, min_running_rpm, max_rpm)
    return f"7E:SET:CJ:{block}:{ch}:{rpm}:E8".encode("ascii")


def build_stir_request_frame(block):
    _check_block(block, allow_all=False)
    return f"7E:REQ:CJ:{block}:E8".encode("ascii")


def parse_stir_response(raw, expected_block):
    """Strictly parse a RES frame and verify it belongs to the requested board."""
    _check_block(str(expected_block), allow_all=False)
    if isinstance(raw, bytes):
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError as exc:
            raise FrameError("磁搅回包不是 ASCII", raw_hex=raw.hex()) from exc
    else:
        text = str(raw)
    clean = text.strip(" \t\r\n")
    parts = clean.split(":")
    if len(parts) != 16 or parts[0] != "7E" or parts[1] != "RES" or parts[-1] != "E8":
        raise FrameError("磁搅 RES 帧头、尾或字段数不合法", raw=clean)
    if parts[2] != str(expected_block):
        raise FrameError(
            f"磁搅数据串板：请求 Block {expected_block}，收到 Board {parts[2]}",
            requested_block=str(expected_block),
            received_block=parts[2],
            raw=clean,
        )
    by_channel = {}
    for index in range(4):
        offset = 3 + index * 3
        token = parts[offset]
        if not token.startswith("CH") or token[2:] not in STIR_CHANNELS:
            raise FrameError(f"磁搅通道标识不合法：{token}", raw=clean)
        channel = token[2:]
        if channel in by_channel:
            raise FrameError(f"磁搅回包重复通道 CH{channel}", raw=clean)
        target_text, actual_text = parts[offset + 1], parts[offset + 2]
        if not _DECIMAL.fullmatch(target_text) or not _DECIMAL.fullmatch(actual_text):
            raise FrameError(f"CH{channel} 的 TGT/RPM 不是非负十进制整数", raw=clean)
        by_channel[channel] = {
            "block": str(expected_block),
            "ch": channel,
            "target_rpm": int(target_text),
            "actual_rpm": int(actual_text),
        }
    return [by_channel[channel] for channel in STIR_CHANNELS]


def modbus_crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc >>= 1
                crc ^= 0xA001
            else:
                crc >>= 1
    return crc


def build_modbus_write_register(slave, register, value):
    if isinstance(slave, bool) or not isinstance(slave, int) or not 1 <= slave <= 247:
        raise InvalidRequestError("Modbus 从站地址必须在 1..247")
    if isinstance(register, bool) or not isinstance(register, int) or not 0 <= register <= 0xFFFF:
        raise InvalidRequestError("Modbus 寄存器地址必须在 0..0xFFFF")
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 0xFFFF:
        raise InvalidRequestError("Modbus 写入值必须在 0..0xFFFF")
    body = struct.pack(">BBHH", slave, 0x06, register, value)
    crc = modbus_crc16(body)
    return body + bytes((crc & 0xFF, crc >> 8))


def build_modbus_read_holding(slave, register, count):
    if isinstance(slave, bool) or not isinstance(slave, int) or not 1 <= slave <= 247:
        raise InvalidRequestError("Modbus 从站地址必须在 1..247")
    if isinstance(register, bool) or not isinstance(register, int) or not 0 <= register <= 0xFFFF:
        raise InvalidRequestError("Modbus 寄存器地址必须在 0..0xFFFF")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 125:
        raise InvalidRequestError("Modbus 读取寄存器数量必须在 1..125")
    if register + count - 1 > 0xFFFF:
        raise InvalidRequestError("Modbus 读取范围越过 0xFFFF")
    body = struct.pack(">BBHH", slave, 0x03, register, count)
    crc = modbus_crc16(body)
    return body + bytes((crc & 0xFF, crc >> 8))


def validate_modbus_write_response(request, response):
    """Accept only an exact 0x06 echo or a well-formed exception for this request."""
    expected_hex = request.hex(" ")
    received_hex = response.hex(" ")
    if len(response) not in (5, 8):
        raise FrameError("Modbus 响应长度不合法", expected=expected_hex, received=received_hex)
    received_crc = response[-2] | (response[-1] << 8)
    if modbus_crc16(response[:-2]) != received_crc:
        raise ChecksumError("Modbus 响应 CRC 不正确", expected=expected_hex, received=received_hex)
    if response[0] != request[0]:
        raise ModbusEchoError(
            f"Modbus 从站地址不匹配：期望 {request[0]}，收到 {response[0]}",
            expected_hex, received_hex,
        )
    if response[1] == (request[1] | 0x80) and len(response) == 5:
        raise ModbusExceptionError(slave=response[0], function=request[1], exception_code=response[2])
    if len(response) == 8 and response == request:
        return response
    raise ModbusEchoError(
        "Modbus 0x06 响应与本次请求不完全一致（地址/功能码/寄存器/值/CRC）",
        expected_hex, received_hex,
    )


def validate_modbus_read_response(request, response, count):
    """Validate a function-0x03 reply and return `count` big-endian register values."""
    expected_hex = request.hex(" ")
    received_hex = response.hex(" ")
    expected_length = 5 + 2 * count
    if len(response) == 5 and response[1] == (request[1] | 0x80):
        received_crc = response[-2] | (response[-1] << 8)
        if modbus_crc16(response[:-2]) != received_crc:
            raise ChecksumError("Modbus 异常响应 CRC 不正确", expected=expected_hex, received=received_hex)
        if response[0] != request[0]:
            raise ModbusEchoError("Modbus 异常响应从站不匹配", expected_hex, received_hex)
        raise ModbusExceptionError(slave=response[0], function=request[1], exception_code=response[2])
    if len(response) != expected_length:
        raise FrameError(
            f"Modbus 0x03 响应长度应为 {expected_length}，收到 {len(response)}",
            expected=expected_hex, received=received_hex,
        )
    received_crc = response[-2] | (response[-1] << 8)
    if modbus_crc16(response[:-2]) != received_crc:
        raise ChecksumError("Modbus 0x03 响应 CRC 不正确", expected=expected_hex, received=received_hex)
    if response[0] != request[0]:
        raise ModbusEchoError("Modbus 0x03 从站地址不匹配", expected_hex, received_hex)
    if response[1] != 0x03:
        raise ModbusEchoError("Modbus 0x03 功能码不匹配", expected_hex, received_hex)
    if response[2] != 2 * count:
        raise FrameError(
            f"Modbus 0x03 字节数应为 {2 * count}，收到 {response[2]}",
            expected=expected_hex, received=received_hex,
        )
    data = response[3:-2]
    return [int.from_bytes(data[offset:offset + 2], "big") for offset in range(0, len(data), 2)]
