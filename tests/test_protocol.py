import unittest

from lf24_mcp.errors import (
    ChecksumError,
    FrameError,
    InvalidRequestError,
    ModbusEchoError,
    ModbusExceptionError,
)
from lf24_mcp.protocol import (
    build_modbus_write_register,
    build_modbus_read_holding,
    build_stir_request_frame,
    build_stir_set_frame,
    modbus_crc16,
    parse_stir_response,
    validate_modbus_write_response,
    validate_modbus_read_response,
)

SAMPLE = "7E:RES:1:CH0:1500:1495:CH1:800:795:CH2:0:0:CH3:2000:2000:E8"


class ProtocolTests(unittest.TestCase):
    def test_documented_stir_frames(self):
        self.assertEqual(build_stir_set_frame("1", "0", 1500), b"7E:SET:CJ:1:0:1500:E8")
        self.assertEqual(build_stir_set_frame("all", "1", 800), b"7E:SET:CJ:all:1:800:E8")
        self.assertEqual(build_stir_set_frame("1", "all", 1500), b"7E:SET:CJ:1:all:1500:E8")
        self.assertEqual(build_stir_request_frame("1"), b"7E:REQ:CJ:1:E8")

    def test_stir_limits_and_confirmed_all_all(self):
        self.assertEqual(build_stir_set_frame("all", "all", 800), b"7E:SET:CJ:all:all:800:E8")
        for args in (("0", "0", 0), ("7", "0", 1), ("1", "4", 1), ("1", "0", -1), ("1", "0", 1), ("1", "0", 149), ("1", "0", 3001)):
            with self.assertRaises(InvalidRequestError):
                build_stir_set_frame(*args)
        with self.assertRaises(InvalidRequestError):
            build_stir_request_frame("all")

    def test_stir_reply_exact_sample(self):
        positions = parse_stir_response(SAMPLE, "1")
        self.assertEqual(len(positions), 4)
        self.assertEqual(positions[0], {"block": "1", "ch": "0", "target_rpm": 1500, "actual_rpm": 1495})
        self.assertEqual([p["ch"] for p in positions], ["0", "1", "2", "3"])
        self.assertEqual(parse_stir_response((SAMPLE + "\r\n").encode(), "1"), positions)
        reordered = "7E:RES:1:CH3:2000:2000:CH1:800:795:CH2:0:0:CH0:1500:1495:E8"
        self.assertEqual(parse_stir_response(reordered, "1"), positions)

    def test_stir_reply_rejects_wrong_board_missing_duplicate_unknown_and_truncated(self):
        bad = [
            SAMPLE.replace("7E:RES:1", "7E:RES:2"),
            SAMPLE.replace(":CH1:800:795", ""),
            SAMPLE.replace(":CH3:2000:2000", ":CH1:2000:2000"),
            SAMPLE.replace(":CH3:2000:2000", ":CH9:2000:2000"),
            SAMPLE.replace(":CH0:1500:1495", ":CH0:-1:1495"),
            SAMPLE[:-2],
            "garbage" + SAMPLE,
        ]
        for response in bad:
            with self.subTest(response=response):
                with self.assertRaises(FrameError):
                    parse_stir_response(response, "1")

    def test_crc_and_documented_light_frame(self):
        frame = build_modbus_write_register(1, 0x0061, 150)
        self.assertEqual(frame.hex(" ").upper(), "01 06 00 61 00 96 58 7A")
        self.assertEqual(modbus_crc16(frame[:6]), 0x7A58)

    def test_modbus_accepts_only_exact_echo(self):
        frame = build_modbus_write_register(1, 0x0061, 150)
        self.assertEqual(validate_modbus_write_response(frame, frame), frame)
        wrong = [
            build_modbus_write_register(1, 0x0060, 150),
            build_modbus_write_register(1, 0x0061, 149),
            bytes.fromhex("01 05 00 61 FF 00 DD E4"),
            bytes.fromhex("01 06 00 61 00 96 58 00"),
            bytes.fromhex("01 06 00 61 00 96 58 7A 00"),
            build_modbus_write_register(2, 0x0061, 150),
        ]
        expected = [
            ModbusEchoError, ModbusEchoError, ModbusEchoError, ChecksumError, FrameError, ModbusEchoError,
        ]
        for response, error_type in zip(wrong, expected):
            with self.subTest(response=response.hex()):
                with self.assertRaises(error_type):
                    validate_modbus_write_response(frame, response)

    def test_modbus_exception_is_not_success(self):
        frame = build_modbus_write_register(1, 0x0061, 150)
        with self.assertRaises(ModbusExceptionError) as caught:
            validate_modbus_write_response(frame, bytes.fromhex("01 86 02 C3 A1"))
        self.assertEqual(caught.exception.details["exception_code"], 2)
        with self.assertRaises(ChecksumError):
            validate_modbus_write_response(frame, bytes.fromhex("01 86 02 C3 A0"))

    def test_modbus_exception_for_other_slave_is_rejected_as_echo_error(self):
        frame = build_modbus_write_register(1, 0x0061, 150)
        with self.assertRaises(ModbusEchoError):
            validate_modbus_write_response(frame, bytes.fromhex("02 86 02 33 A1"))

    def test_modbus_read_holding_request_and_reply(self):
        request = build_modbus_read_holding(1, 0x0060, 4)
        self.assertEqual(request.hex(" ").upper(), "01 03 00 60 00 04 44 17")
        body = bytes((1, 0x03, 8, 0, 10, 0, 20, 0, 250, 0, 255))
        crc = modbus_crc16(body)
        response = body + bytes((crc & 0xFF, crc >> 8))
        self.assertEqual(validate_modbus_read_response(request, response, 4), [10, 20, 250, 255])

    def test_modbus_read_rejects_bad_crc_length_slave_function_count(self):
        request = build_modbus_read_holding(1, 0x0060, 4)
        body = bytearray((1, 0x03, 8, 0, 10, 0, 20, 0, 250, 0, 255))
        crc = modbus_crc16(bytes(body))
        good = bytes(body) + bytes((crc & 0xFF, crc >> 8))
        with self.assertRaises(ChecksumError):
            validate_modbus_read_response(request, good[:-1] + bytes((good[-1] ^ 1,)), 4)
        with self.assertRaises(FrameError):
            validate_modbus_read_response(request, good, 2)
        wrong_slave = bytearray(good); wrong_slave[0] = 2; crc = modbus_crc16(bytes(wrong_slave[:-2])); wrong_slave[-2:] = bytes((crc & 0xFF, crc >> 8))
        with self.assertRaises(ModbusEchoError):
            validate_modbus_read_response(request, bytes(wrong_slave), 4)
        wrong_func = bytearray(good); wrong_func[1] = 4; crc = modbus_crc16(bytes(wrong_func[:-2])); wrong_func[-2:] = bytes((crc & 0xFF, crc >> 8))
        with self.assertRaises(ModbusEchoError):
            validate_modbus_read_response(request, bytes(wrong_func), 4)
        wrong_count = bytearray(good); wrong_count[2] = 6; crc = modbus_crc16(bytes(wrong_count[:-2])); wrong_count[-2:] = bytes((crc & 0xFF, crc >> 8))
        with self.assertRaises(FrameError):
            validate_modbus_read_response(request, bytes(wrong_count), 4)
        with self.assertRaises(ModbusExceptionError):
            validate_modbus_read_response(request, bytes.fromhex("01 83 02 C0 F1"), 4)


if __name__ == "__main__":
    unittest.main()
