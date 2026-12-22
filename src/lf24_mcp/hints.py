"""Neutral, actionable hints for communication anomalies.

These strings intentionally describe possibilities and user choices; they do not
diagnose a hardware fault or claim that GetRPM is certainly the cause.
"""
from __future__ import annotations

GETRPM_USER_MESSAGE = (
    "LF24 主机盒触摸屏上位机的 GetRPM 功能开启时会持续轮询磁搅，与 MCP 争用通讯通道。"
    "此时 MCP 可能读到串板、乱码、校验错误或部分缺失的数据，不一定是仪器或线缆损坏。"
    "请先停止进一步写入，核对触摸屏是否开着 GetRPM。"
    "若你要保持上位机的 GetRPM，请不要同时使用 MCP 控制；"
    "若你同意暂时交给 MCP，请先暂停/关闭 GetRPM 及其他轮询程序，再重新只读检查。"
    "MCP 无法检测或关闭上位机功能，也不会自动重发写入。"
)

CORRUPTION_HINT = (
    "回包有串板、乱码、校验失败或部分缺失：可能是同一通讯链路上还有其他轮询者，"
    "请优先检查 LF24 主机盒触摸屏上位机的 GetRPM 或其他串口轮询程序；也可能是连接、干扰、"
    "端口/驱动、波特率或无线链路问题，不能仅凭这些现象确诊仪器/线缆损坏或认定唯一原因。"
    "MCP 无法检测或关闭 GetRPM。请先停止依赖该回读的后续写入，询问用户 GetRPM 是否开启并由用户"
    "决定保留哪个控制端；若继续使用 MCP，请先由用户暂停/关闭 GetRPM 及其他轮询程序，再做只读完整复查。"
    "不要自动重发写入。"
)
CORRUPTION_NEXT_STEP = (
    "先停止写入；询问用户主机盒触摸屏 GetRPM 是否开启、要保留哪个控制端；"
    "若用户同意交给 MCP，请用户先暂停/关闭 GetRPM 和其他轮询程序，然后只读完整复查。不要自动重发写入。"
)

TIMEOUT_PARTIAL_HINT = (
    "收到部分字节后超时或帧不完整：可能是同一通讯链路上其他轮询者/干扰（尤其主机盒触摸屏 GetRPM），"
    "也可能与连接、端口/驱动、波特率或无线链路有关。请先停止写入，询问用户 GetRPM 是否开启并让用户"
    "选择控制端；若继续使用 MCP，请用户先暂停/关闭 GetRPM 及其他轮询程序，再做只读完整复查。"
    "不要自动重发写入。"
)
TIMEOUT_PARTIAL_NEXT_STEP = (
    "停止依赖该回读的写入；先请用户核对 GetRPM/其他轮询者并选择控制端；"
    "若转交 MCP，由用户关闭 GetRPM 等轮询程序后只读复查。不要自动重发。"
)

TIMEOUT_NO_BYTES_HINT = (
    "完全无回包：请先检查设备连接、电源、端口、驱动、波特率和无线链路（如 LoRa），"
    "不能仅凭无回包认定为 GetRPM 占用。请先停止写入，请用户确认设备状态后再只读复查。"
    "若之前已发出写入而结果未确认，不要自动重发。"
)
TIMEOUT_NO_BYTES_NEXT_STEP = (
    "先检查连接/电源/端口/驱动/波特率/无线链路，并请用户确认设备状态；只读复查后再决定下一步。"
    "不要自动重发已发出的写入。"
)

CONNECTION_HINT = (
    "串口打开/I/O 异常：先检查设备连接、电源、端口、驱动以及是否被其他程序占用；"
    "不能仅凭该异常确认或排除 GetRPM。若之前已发出写入而结果未确认，不要自动重发；"
    "请先停止写入并请用户确认设备状态，再做只读复查。"
)
CONNECTION_NEXT_STEP = (
    "检查连接/电源/端口/驱动；若之前有写入，不要自动重发，先请用户确认状态并只读复查。"
)

PARTIAL_READ_HINT = (
    "同一读取里有的部分正常、有的失败或缺失：可能是同一通讯链路上还有其他轮询者"
    "（尤其主机盒触摸屏 GetRPM），也需核查连接、干扰、端口/驱动、波特率或无线链路。"
    "请先停止依赖这些读数的后续写入，询问用户 GetRPM 是否开启并由用户决定控制端；"
    "若继续使用 MCP，请用户先暂停/关闭 GetRPM 及其他轮询程序，再做只读完整复查。"
    "未确认的回读不要当成功，不要自动重发写入。"
)
PARTIAL_READ_NEXT_STEP = (
    "停止写入并保留已读部分；询问用户 GetRPM/其他轮询者并让其决定控制端；"
    "用户关闭冲突来源后只读完整复查；不要自动重发。"
)

TARGET_MISMATCH_HINT = (
    "若回包本身合法（没有串板、乱码、CRC 错误），只是磁搅目标值与请求不一致，"
    "也可能是回读延迟或 PID 调节尚未稳定，不等同于串口争用。请等待后用 get_stirrer 只读复查，"
    "不要自动重发 SET。若同时看到串板/乱码/校验错误，再按 GetRPM/其他轮询争用处理。"
)
TARGET_MISMATCH_NEXT_STEP = (
    "先停止后续依赖步骤，等待后用 get_stirrer 只读复查目标/实际值；不要自动重发 SET。"
)

LIGHT_READBACK_MISMATCH_HINT = (
    "写入回显成功但 Modbus 回读与请求不一致：这不一定是串口争用；也可能是其他控制端/程序改写了设定。"
    "请先停止后续写入，只读复查当前寄存器并询问用户/排查是否有其他控制端；不要自动重发写入。"
)
LIGHT_READBACK_MISMATCH_NEXT_STEP = (
    "停止后续写入；只读回查灯光寄存器并询问用户是否有其他控制端修改；不要自动重发。"
)


def _code(error):
    if isinstance(error, dict):
        return error.get("error_code") or error.get("code")
    return getattr(error, "code", None)


def _details(error):
    if isinstance(error, dict):
        return error
    return getattr(error, "details", {}) or {}


def _has_partial_bytes(error):
    details = _details(error)
    return bool(details.get("partial_ascii") or details.get("response_hex"))


def error_hint_fields(error):
    """Return hint/next_step for one error exception or recorded error dict."""
    code = _code(error)
    if code in ("invalid_response", "checksum_mismatch", "modbus_echo_mismatch"):
        return {"hint": CORRUPTION_HINT, "next_step": CORRUPTION_NEXT_STEP}
    if code == "response_timeout":
        if _has_partial_bytes(error):
            return {"hint": TIMEOUT_PARTIAL_HINT, "next_step": TIMEOUT_PARTIAL_NEXT_STEP}
        return {"hint": TIMEOUT_NO_BYTES_HINT, "next_step": TIMEOUT_NO_BYTES_NEXT_STEP}
    if code in ("serial_io_error", "port_open_failed", "device_offline"):
        return {"hint": CONNECTION_HINT, "next_step": CONNECTION_NEXT_STEP}
    return {}


def errors_hint_fields(errors, partial_read=False):
    """Choose one top-level hint for a list of per-block errors."""
    if not errors:
        return {}
    codes = [_code(error) for error in errors]
    if any(code in ("invalid_response", "checksum_mismatch", "modbus_echo_mismatch") for code in codes):
        return {"hint": CORRUPTION_HINT, "next_step": CORRUPTION_NEXT_STEP}
    if any(code == "response_timeout" and _has_partial_bytes(error) for code, error in zip(codes, errors)):
        return {"hint": TIMEOUT_PARTIAL_HINT, "next_step": TIMEOUT_PARTIAL_NEXT_STEP}
    if partial_read:
        return {"hint": PARTIAL_READ_HINT, "next_step": PARTIAL_READ_NEXT_STEP}
    if any(code == "response_timeout" for code in codes):
        return {"hint": TIMEOUT_NO_BYTES_HINT, "next_step": TIMEOUT_NO_BYTES_NEXT_STEP}
    if any(code in ("serial_io_error", "port_open_failed", "device_offline") for code in codes):
        return {"hint": CONNECTION_HINT, "next_step": CONNECTION_NEXT_STEP}
    return {}


def contention_guide():
    """Structured field returned by get_device_guide()."""
    return {
        "title": "触摸屏上位机 GetRPM 与通讯争用（现场必读）",
        "severity": "read-before-write / stop-and-ask on communication anomalies",
        "mechanism": (
            "LF24 主机盒上的触摸屏/上位机有 GetRPM 功能。开启后它会持续主动轮询磁搅，"
            "与外部 MCP 争用同一条通讯链路，并且上位机优先级高于 MCP。"
        ),
        "mcp_cannot": (
            "MCP 的线程锁、文件锁和每次调用关闭串口只协调 MCP 自己；"
            "MCP 不能锁定、抢占、检测、关闭或修改机上触摸屏/上位机的 GetRPM，"
            "也不能禁用 DSH 插件、重置串口驱动、拔插设备或反复重试来抢通道。"
        ),
        "user_message": GETRPM_USER_MESSAGE,
        "ask_user": (
            "请先问用户：LF24 主机盒触摸屏上位机的 GetRPM 现在是否开启/正在轮询？"
            "你希望保留上位机 GetRPM，还是暂时暂停/关闭它并把控制交给 MCP？"
        ),
        "user_choice_keep_hmi": (
            "若用户要保留上位机 GetRPM，MCP 必须让出控制，不并发轮询或写入；"
            "只说明不能同时用 MCP 控制。"
        ),
        "user_choice_handover_to_mcp": (
            "若用户同意暂时把控制交给 MCP：请用户先暂停/关闭 GetRPM 以及触摸中控、"
            "串口调试助手等其他轮询者，再由 MCP 只读完整复查；不要自动操作触摸屏、改设置或重启驱动。"
        ),
        "troubleshooting": [
            {
                "observation": "能收到字节，但出现串板（如请求 Block1 收到 Board4 / 请求 Block4 收到 Board6）、非 ASCII/乱码、CRC 错误、只读回部分 Block，或同一 get_status 有的 Block 正常有的失败",
                "first_check": "优先核对同一通讯链路上是否还有其他轮询者，尤其是主机盒触摸屏上位机的 GetRPM；同时不排除连接/干扰/端口/驱动/波特率/无线链路。不能仅凭这些现象 100% 确诊。",
                "action": "停止依赖这些读数的后续写入；询问用户 GetRPM 是否开启并让用户决定控制端；不要认定仪器/线缆/MCP 已损坏。",
            },
            {
                "observation": "完全无回包 / 超时且一个字节也没收到",
                "first_check": "先查设备连接、电源、端口、驱动、波特率或无线/LoRa 链路；不要一律归因于 GetRPM。",
                "action": "停止写入，请用户确认设备状态后再只读复查；若此前已发出写入而结果未知，禁止自动重发。",
            },
            {
                "observation": "磁搅 SET 后的瞬时回读目标不一致，但回包合法（没有串板/乱码/CRC 错误）",
                "first_check": "可能是回读延迟或 PID 调节尚未稳定，不等同于串口占用乱码。",
                "action": "等待后用 get_stirrer 只读复查；不要自动重发 SET。不要更改 PID、超时或重试策略来“修”这个现象。",
            },
        ],
        "recovery_order": [
            "停止依赖异常读数的后续写入（不自动重发结果未知的写入）。",
            "核对并让用户选择控制权：保留上位机 GetRPM，或暂时交给 MCP。",
            "由用户处理冲突来源：暂停/关闭 GetRPM 及其他串口轮询程序；MCP 不自动操作触摸屏/驱动/插件。",
            "用只读工具（如 get_status）做只读完整复查；只有干净、合法、完整的回读才继续。",
            "区分已完成 / 部分完成 / 结果未知；未确认的回读或写入不得报告为成功，不得宣称全机关停成功。",
        ],
        "no_verified_global_stop": (
            "没有已验证的全局急停；串口重置、关闭软件、卸载或禁用插件都不会代替停机。"
            "rpm=0 只是对指定磁搅通道的正常写入设定，仍需回读确认。"
        ),
        "detailed_reference": "HARDWARE.md → 触摸屏上位机 GetRPM 与通讯争用（现场必读）",
    }


def hint_for_error(error):
    """Backward-friendly single-string helper."""
    return error_hint_fields(error).get("hint")
