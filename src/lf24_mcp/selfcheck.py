"""Offline protocol self-check. Never claims that real hardware was tested."""
from __future__ import annotations

from .errors import InvalidRequestError, ModbusExceptionError, ModbusEchoError
from .protocol import (
    build_modbus_write_register,
    build_stir_request_frame,
    build_stir_set_frame,
    parse_stir_response,
    validate_modbus_write_response,
)


def main():
    assert build_stir_set_frame("1", "0", 1500).decode() == "7E:SET:CJ:1:0:1500:E8"
    assert build_stir_set_frame("all", "1", 800).decode() == "7E:SET:CJ:all:1:800:E8"
    assert build_stir_set_frame("1", "all", 1500).decode() == "7E:SET:CJ:1:all:1500:E8"
    assert build_stir_set_frame("all", "all", 800).decode() == "7E:SET:CJ:all:all:800:E8"
    assert build_stir_set_frame("1", "0", 0).decode() == "7E:SET:CJ:1:0:0:E8"
    assert build_stir_set_frame("1", "0", 150).decode() == "7E:SET:CJ:1:0:150:E8"
    assert build_stir_set_frame("1", "0", 3000).decode() == "7E:SET:CJ:1:0:3000:E8"
    assert build_stir_request_frame("1") == b"7E:REQ:CJ:1:E8"
    sample = "7E:RES:1:CH0:1500:1495:CH1:800:795:CH2:0:0:CH3:2000:2000:E8"
    positions = parse_stir_response(sample, "1")
    assert len(positions) == 4 and positions[0] == {"block": "1", "ch": "0", "target_rpm": 1500, "actual_rpm": 1495}
    for bad in (
        sample.replace("7E:RES:1", "7E:RES:2"),
        sample.replace(":CH1:800:795", ""),
        sample.replace(":CH3:2000:2000", ":CH1:2000:2000"),
        sample.replace(":CH3:2000:2000", ":CH9:2000:2000"),
        sample[:-2],
    ):
        try:
            parse_stir_response(bad, "1")
        except Exception:
            pass
        else:
            raise AssertionError(f"unexpectedly accepted: {bad}")
    frame = build_modbus_write_register(1, 0x0061, 150)
    assert frame.hex(" ").upper() == "01 06 00 61 00 96 58 7A"
    validate_modbus_write_response(frame, frame)
    for bad in (
        build_modbus_write_register(1, 0x0060, 150),
        build_modbus_write_register(1, 0x0061, 149),
        bytes.fromhex("01 05 00 61 FF 00 DD E4"),
        bytes.fromhex("01 06 00 61 00 96 58 00"),
    ):
        try:
            validate_modbus_write_response(frame, bad)
        except Exception:
            pass
        else:
            raise AssertionError("unexpectedly accepted Modbus mismatch")
    exception = bytes.fromhex("01 86 02 C3 A1")
    try:
        validate_modbus_write_response(frame, exception)
    except ModbusExceptionError as exc:
        assert exc.details["exception_code"] == 2
    else:
        raise AssertionError("did not identify Modbus exception")
    for bad_rpm in (-1, 1, 149, 3001):
        try:
            build_stir_set_frame("1", "0", bad_rpm)
        except InvalidRequestError:
            pass
        else:
            raise AssertionError(f"invalid rpm accepted: {bad_rpm}")
    print("LF24 OFFLINE PROTOCOL SELF-CHECK PASS | wire format only | no serial opened | no hardware tested")


if __name__ == "__main__":
    main()
