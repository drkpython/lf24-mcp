"""Explicit hardware binding, hot-plug detection, and per-call locked serial access."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
import json
import os
import re
import tempfile
import threading

from filelock import FileLock, Timeout as FileLockTimeout
import serial.tools.list_ports
from serial.tools.list_ports_common import ListPortInfo

from .errors import (
    DeviceBusyError,
    DeviceIdentityError,
    DeviceNotFoundError,
    DeviceOfflineError,
    InvalidRequestError,
    RegistryBusyError,
)
from .protocol import CH340_VID, build_modbus_read_holding, build_stir_request_frame
from .transport import SerialBus, port_lock_path

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")


def _normalize_port(port):
    return port.strip().upper() if os.name == "nt" else port.strip()


def _optional_text(value):
    return value.strip() or None if isinstance(value, str) else value


def _port_summary(info: ListPortInfo):
    return {
        "port": info.device,
        "description": info.description or "",
        "manufacturer": info.manufacturer or "",
        "product": info.product or "",
        "vid": f"0x{info.vid:04X}" if info.vid is not None else None,
        "pid": f"0x{info.pid:04X}" if info.pid is not None else None,
        "serial_number": info.serial_number,
        "location": info.location,
    }


def _is_ch340_candidate(info):
    # All WCH USB-serial parts share this vendor ID. It is a discovery hint,
    # not proof that the device is an LF24.
    return info.vid == CH340_VID


def _fingerprint(info):
    return {
        "vid": info.vid,
        "pid": info.pid,
        "serial_number": _optional_text(info.serial_number),
        "location": _optional_text(info.location),
    }


def _auto_device_id(port):
    base = re.split(r"[\\/]", port.strip())[-1]
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "-", base).strip("-") or "PORT"
    if not cleaned[0].isalpha():
        cleaned = "PORT-" + cleaned
    return ("LF24-" + cleaned)[:32].rstrip("-_")


def _error_summary(exc):
    return {"error_code": getattr(exc, "code", type(exc).__name__), "error": str(exc)}


def _matches(binding, info):
    fp = binding["fingerprint"]
    if info.vid != fp["vid"] or info.pid != fp["pid"]:
        return False
    stored_serial, stored_location = _optional_text(fp.get("serial_number")), _optional_text(fp.get("location"))
    if _optional_text(info.serial_number) != stored_serial:
        return False
    if _optional_text(info.location) != stored_location:
        return False
    # Re-locating a unit under a different COM name is allowed only when both
    # a non-null USB serial and physical location were recorded at bind time.
    if stored_serial is None or stored_location is None:
        if _normalize_port(info.device) != _normalize_port(binding["port"]):
            return False
    return True


class DeviceManager:
    def __init__(self, settings, port_lister=None):
        self.settings = settings
        self._lister = port_lister or serial.tools.list_ports.comports
        self._lock = threading.RLock()
        self.state_dir = settings.state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.registry_path = self.state_dir / "devices.json"
        self.registry_lock_path = self.state_dir / "registry.lock"
        self._registry = self._load()

    def _load(self):
        if not self.registry_path.exists():
            return {"version": 1, "devices": {}}
        try:
            value = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise InvalidRequestError(f"设备绑定文件无法读取：{self.registry_path}：{exc}") from exc
        if not isinstance(value, dict) or value.get("version") != 1 or not isinstance(value.get("devices"), dict):
            raise InvalidRequestError(f"设备绑定文件格式不支持：{self.registry_path}")
        return value

    def _write_registry(self, data):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix="devices-", suffix=".tmp", dir=self.state_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.registry_path)
        except Exception:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    @contextmanager
    def _registry_guard(self):
        lock = FileLock(str(self.registry_lock_path), timeout=5, thread_local=False)
        try:
            lock.acquire()
        except FileLockTimeout as exc:
            raise RegistryBusyError("设备绑定文件正被另一个进程使用，请稍后重试。") from exc
        try:
            yield
        finally:
            lock.release()

    def _reload(self):
        self._registry = self._load()

    def _ports(self):
        return list(self._lister())

    def _find_info(self, binding, ports=None):
        for info in ports if ports is not None else self._ports():
            if _matches(binding, info):
                return info
        return None

    def close_all(self):
        """No persistent handles: every open_bus call closes before returning."""

    def _probe_port(self, info):
        result = {"stirrer": False, "light": False, "lf24": False, "errors": []}
        probe_settings = replace(
            self.settings,
            ascii_timeout_s=min(self.settings.ascii_timeout_s, 0.6),
            modbus_timeout_s=min(self.settings.modbus_timeout_s, 0.4),
            readback_delay_s=0.0,
        )
        try:
            bus = SerialBus(info.device, probe_settings)
        except Exception as exc:
            result["errors"].append({"phase": "open", **_error_summary(exc)})
            return result
        try:
            try:
                bus.request_ascii(build_stir_request_frame("1"), "1")
                result["stirrer"] = True
            except Exception as exc:
                result["errors"].append({"phase": "stirrer_probe", **_error_summary(exc)})
            try:
                bus.modbus_read_holding(build_modbus_read_holding(1, 0x0060, 4), 4)
                result["light"] = True
            except Exception as exc:
                result["errors"].append({"phase": "light_probe", **_error_summary(exc)})
        finally:
            bus.close()
        # Only the structured magnetic-stirrer reply is distinctive enough to
        # identify an LF24 automatically. A generic Modbus answer alone is not.
        result["lf24"] = result["stirrer"]
        result["light_only_candidate"] = result["light"] and not result["stirrer"]
        return result

    def scan_ports(self, probe=True):
        with self._lock:
            ports = self._ports()
            with self._registry_guard():
                self._reload()
                existing_by_port = {
                    _normalize_port(binding["port"]): device_id
                    for device_id, binding in self._registry["devices"].items()
                }
            rows = []
            found = []
            for info in ports:
                row = {
                    "port": info.device,
                    "description": info.description or "",
                    "hwid": info.hwid or "",
                    "manufacturer": info.manufacturer or "",
                    "product": info.product or "",
                    "serial_number": info.serial_number,
                    "location": info.location,
                    "existing_device_id": existing_by_port.get(_normalize_port(info.device)),
                }
                if probe:
                    probe_result = self._probe_port(info)
                    row["probe"] = probe_result
                    row["lf24"] = probe_result["lf24"]
                    if probe_result["lf24"]:
                        found.append((info, probe_result))
                rows.append(row)
            if not probe:
                return {"ports": rows, "auto_bound": [], "unchanged_bindings": sorted(existing_by_port.values())}

            updated = None
            bound_rows = {}
            with self._registry_guard():
                self._reload()
                devices = dict(self._registry["devices"])
                removed_ids = []
                for info, _probe_result in found:
                    normalized = _normalize_port(info.device)
                    for device_id, binding in list(devices.items()):
                        if _normalize_port(binding["port"]) == normalized or _matches(binding, info):
                            removed_ids.append(device_id)
                            devices.pop(device_id, None)
                    desired = _auto_device_id(info.device)
                    if desired in devices:
                        removed_ids.append(desired)
                        devices.pop(desired, None)
                    devices[desired] = {
                        "port": info.device,
                        "fingerprint": _fingerprint(info),
                        "auto_by_port": True,
                    }
                    bound_rows[normalized] = desired
                updated_devices = sorted(devices)
                changed = bool(found) and (
                    devices != self._registry["devices"] or bound_rows != {}
                )
                if changed:
                    candidate_registry = {"version": self._registry["version"], "devices": devices}
                    self._write_registry(candidate_registry)
                    self._registry = candidate_registry
                else:
                    # Auto-binding by discovered port is the intended result;
                    # if an identical binding already exists no disk write is needed.
                    self._registry = candidate_registry if changed else self._registry
                # If nothing was newly written, existing rows still know their ID.
                for row in rows:
                    normalized = _normalize_port(row["port"])
                    if normalized in bound_rows:
                        row["device_id"] = bound_rows[normalized]
                        row["auto_bound"] = True
                    elif row.get("existing_device_id"):
                        row["device_id"] = row["existing_device_id"]
                        row["auto_bound"] = False
                    else:
                        row["device_id"] = None
                    row.pop("existing_device_id", None)
                return {
                    "ports": rows,
                    "auto_bound": sorted(bound_rows.values()),
                    "removed_old_ids": sorted(set(removed_ids) - set(bound_rows.values())),
                    "unchanged_bindings": updated_devices,
                }

    def list_devices(self):
        with self._lock:
            with self._registry_guard():
                self._reload()
                ports = self._ports()
                devices = []
                claimed = set()
                for device_id, binding in sorted(self._registry["devices"].items()):
                    info = self._find_info(binding, ports)
                    if info is not None:
                        claimed.add(_normalize_port(info.device))
                        devices.append({
                            "device_id": device_id,
                            "status": "online",
                            "port": info.device,
                            **_port_summary(info),
                        })
                    else:
                        same_name = next(
                            (p for p in ports if _normalize_port(p.device) == _normalize_port(binding["port"])), None
                        )
                        status = "identity_changed" if same_name is not None else "offline"
                        devices.append({
                            "device_id": device_id,
                            "status": status,
                            "last_known_port": binding["port"],
                            "hint": (
                                "该串口现在不是绑定时的那台 CH340 设备，已拒绝自动操作；请核对后重新绑定。"
                                if status == "identity_changed" else "设备未连接或换了 USB 位置；可重新插入后重试，若仍离线请重新绑定。"
                            ),
                        })
                unbound = []
                for info in ports:
                    if _normalize_port(info.device) in claimed or not _is_ch340_candidate(info):
                        continue
                    unbound.append(_port_summary(info))
                return {"devices": devices, "unbound_candidate_ports": unbound}

    def bind_device(self, port, name=None):
        normalized = _normalize_port(port)
        with self._lock:
            with self._registry_guard():
                self._reload()
                ports = self._ports()
                info = next((p for p in ports if _normalize_port(p.device) == normalized), None)
                if info is None:
                    raise DeviceNotFoundError(
                        f"没有找到串口 {port}。可先调用 list_devices 查看当前端口；绑定前不会向设备发送指令。",
                        port=port,
                    )
                if name is None:
                    index = 1
                    while f"LF24-{index}" in self._registry["devices"]:
                        index += 1
                    name = f"LF24-{index}"
                if not _NAME.fullmatch(name):
                    raise InvalidRequestError("device_id 必须以字母开头，只能包含字母、数字、下划线、连字符，最长 32 位")
                if name in self._registry["devices"]:
                    raise InvalidRequestError(
                        f"绑定名 {name} 已存在。若要更换端口，请先 unbind_device；已有绑定不会被静默覆盖。"
                    )
                duplicate = next(
                    (key for key, binding in self._registry["devices"].items() if _matches(binding, info)), None
                )
                if duplicate is not None:
                    raise InvalidRequestError(f"这个物理串口已经绑定为 {duplicate}，不重复绑定。")
                # Explicit user-selected port. Only a read-only REQ is sent to validate.
                probe_bus = SerialBus(info.device, self.settings)
                try:
                    first_board = probe_bus.request_ascii(build_stir_request_frame("1"), "1")
                finally:
                    probe_bus.close()
                binding = {"port": info.device, "fingerprint": _fingerprint(info)}
                updated = {
                    "version": self._registry["version"],
                    "devices": {**self._registry["devices"], name: binding},
                }
                self._write_registry(updated)
                self._registry = updated
                return {"device_id": name, **_port_summary(info), "probe_block1": first_board}

    def unbind_device(self, device_id):
        with self._lock:
            with self._registry_guard():
                self._reload()
                if device_id not in self._registry["devices"]:
                    raise DeviceNotFoundError(f"没有名为 {device_id} 的绑定。")
                binding = self._registry["devices"][device_id]
                # Refuse to claim an unbind if another program currently owns
                # this port. Our own operations hold the registry lock above.
                guarded_ports = {binding["port"]}
                current = self._find_info(binding)
                if current is not None:
                    guarded_ports.add(current.device)
                guards = []
                try:
                    for port in sorted(guarded_ports):
                        path = port_lock_path(port, self.settings)
                        path.parent.mkdir(parents=True, exist_ok=True)
                        guard = FileLock(str(path), timeout=0, thread_local=False)
                        guard.acquire()
                        guards.append(guard)
                except FileLockTimeout as exc:
                    for guard in reversed(guards):
                        guard.release()
                    raise DeviceBusyError(
                        f"{device_id} 的串口正被另一个进程占用，无法解绑；请先关闭那个程序。",
                        device_id=device_id,
                    ) from exc
                try:
                    updated_devices = dict(self._registry["devices"])
                    updated_devices.pop(device_id)
                    updated = {"version": self._registry["version"], "devices": updated_devices}
                    self._write_registry(updated)
                    self._registry = updated
                finally:
                    for guard in reversed(guards):
                        guard.release()
                return {"device_id": device_id, "removed_binding": binding}

    @contextmanager
    def open_bus(self, device_id):
        """Open, validate identity, perform one tool call's I/O, then close.

        The registry lock and per-port lock are held for this entire call. It
        serializes all our hardware operations across processes without holding
        COM3 forever while the MCP process is idle.
        """
        with self._lock:
            with self._registry_guard():
                self._reload()
                binding = self._registry["devices"].get(device_id)
                if binding is None:
                    raise DeviceNotFoundError(
                        f"没有绑定名为 {device_id} 的设备。请先调用 list_devices，并在用户确认端口后 bind_device。"
                    )
                ports = self._ports()
                info = self._find_info(binding, ports)
                if info is None:
                    same_name = next(
                        (p for p in ports if _normalize_port(p.device) == _normalize_port(binding["port"])), None
                    )
                    if same_name is not None:
                        raise DeviceIdentityError(
                            f"{device_id} 原来的串口 {binding['port']} 已出现不同身份的 USB 设备；拒绝自动操作。",
                            device_id=device_id,
                        )
                    raise DeviceOfflineError(
                        f"{device_id} 当前离线或不在原 USB 位置。若刚拔出，请重新插入；不会自动重发结果未知的写入。",
                        device_id=device_id,
                    )
                bus = SerialBus(info.device, self.settings)
                try:
                    yield bus
                finally:
                    bus.close()
