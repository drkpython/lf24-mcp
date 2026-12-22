"""Error types for the LF24 hardware bridge.

Each error has a stable code so agents can tell a rejected request from an
unknown device state without parsing Chinese error prose.
"""

from .hints import error_hint_fields


class LF24Error(Exception):
    code = "lf24_error"

    def __init__(self, message, **details):
        super().__init__(message)
        self.message = message
        self.details = details

    def as_dict(self):
        payload = {"status": "error", "error_code": self.code, "error": self.message, **self.details}
        for key, value in error_hint_fields(self).items():
            payload.setdefault(key, value)
        return payload


class InvalidRequestError(LF24Error):
    code = "invalid_request"


class UnsupportedCombinationError(InvalidRequestError):
    code = "unsupported_combination"


class DeviceNotFoundError(LF24Error):
    code = "device_not_bound"


class DeviceBusyError(LF24Error):
    code = "port_busy"


class RegistryBusyError(LF24Error):
    code = "registry_busy"


class JournalError(LF24Error):
    code = "journal_error"


class DeviceOfflineError(LF24Error):
    code = "device_offline"


class DeviceIdentityError(LF24Error):
    code = "device_identity_changed"


class PortOpenError(LF24Error):
    code = "port_open_failed"


class TransportError(LF24Error):
    code = "serial_io_error"


class ResponseTimeoutError(LF24Error):
    code = "response_timeout"


class FrameError(LF24Error):
    code = "invalid_response"


class ChecksumError(FrameError):
    code = "checksum_mismatch"


class ModbusExceptionError(LF24Error):
    code = "modbus_exception"

    def __init__(self, slave, function, exception_code):
        super().__init__(
            f"Modbus 从站 {slave} 拒绝了功能码 0x{function:02X}：异常码 0x{exception_code:02X}",
            slave=slave,
            function=function,
            exception_code=exception_code,
        )


class ModbusEchoError(FrameError):
    code = "modbus_echo_mismatch"

    def __init__(self, message, expected_hex, received_hex):
        super().__init__(message, expected=expected_hex, received=received_hex)
