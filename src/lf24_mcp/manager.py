"""Explicit hardware binding, hot-plug detection, and lifetime-locked buses."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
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
from .protocol import CH340_VID, build_stir_request_frame
from .transport import SerialBus, port_lock_path

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")


def _normalize_port(port):
    return port.strip().upper() if os.name == "nt" else port.strip()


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
    def optional_text(value):
        return value.strip() or None if isinstance(value, str) else value

    return {
        "vid": info.vid,
        "pid": info.pid,
        "serial_number": optional_text(info.serial_number),
        "location": optional_text(info.location),
    }


def _matches(binding, info):
    fp = binding["fingerprint"]
    if info.vid != fp["vid"] or info.pid != fp["pid"]:
        return False
    def optional_text(value):
        return value.strip() or None if isinstance(value, str) else value

    stored_serial, stored_location = optional_text(fp.get("serial_number")), optional_text(fp.get("location"))
    if optional_text(info.serial_number) != stored_serial:
        return False
    if optional_text(info.location) != stored_location:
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
        self._buses = {}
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
            raise RegistryBusyError("设备绑定文件正被另一个进程修改，请稍后重试。") from exc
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

    def _drop(self, device_id):
        bus = self._buses.pop(device_id, None)
        if bus is not None:
            bus.close()

    def invalidate(self, device_id, bus=None):
        with self._lock:
            current = self._buses.get(device_id)
            if bus is None or current is bus:
                self._drop(device_id)

    def close_all(self):
        with self._lock:
            for device_id in list(self._buses):
                self._drop(device_id)

    def list_devices(self):
        with self._lock:
            with self._registry_guard():
                self._reload()
                ports = self._ports()
                devices = []
                claimed = set()
                for device_id, binding in sorted(self._registry["devices"].items()):
                    info = self._find_info(binding, ports)
                    cached = self._buses.get(device_id)
                    if info is not None:
                        claimed.add(_normalize_port(info.device))
                        if cached is not None and _normalize_port(cached.port) != _normalize_port(info.device):
                            self._drop(device_id)
                        devices.append({
                            "device_id": device_id,
                            "status": "online",
                            "port": info.device,
                            **_port_summary(info),
                        })
                    else:
                        if cached is not None:
                            self._drop(device_id)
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
                                if status == "identity_changed" else "设备未连接或换了 USB 位置；重新插入后可重试，若仍离线请重新绑定。"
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
                if not _is_ch340_candidate(info):
                    raise InvalidRequestError(
                        f"{info.device} 的 USB 厂商不是 WCH/CH340 候选（VID={_port_summary(info)['vid']}），拒绝绑定。",
                        port=info.device,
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
                # A port already owned by any live MCP process cannot be
                # unbound: refuse instead of claiming a race-prone revoke.
                cached = self._buses.get(device_id)
                guarded_ports = {binding["port"]}
                if cached is not None:
                    guarded_ports.add(cached.port)
                    self._drop(device_id)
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
                        f"{device_id} 的串口正被另一个 MCP 进程占用，无法解绑；请先关闭那个会话。",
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

    def get_bus(self, device_id):
        with self._lock:
            with self._registry_guard():
                self._reload()
                binding = self._registry["devices"].get(device_id)
                cache = self._buses.get(device_id)
                if binding is None:
                    if cache is not None:
                        self._drop(device_id)
                    raise DeviceNotFoundError(
                        f"没有绑定名为 {device_id} 的设备。请先调用 list_devices，并在用户确认端口后 bind_device。"
                    )
                ports = self._ports()
                info = self._find_info(binding, ports)
                if info is None:
                    if cache is not None:
                        self._drop(device_id)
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
                if cache is not None and (
                    not cache.is_open or _normalize_port(cache.port) != _normalize_port(info.device)
                ):
                    self._drop(device_id)
                    cache = None
                if cache is None:
                    cache = SerialBus(info.device, self.settings)
                    self._buses[device_id] = cache
                return cache
