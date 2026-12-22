"""Non-blocking software version check for LF24 MCP.

This module only reads public release metadata. It never downloads or replaces
packages, never touches the serial port, and never raises into startup/tool
traffic. A failed or slow network check is simply left as unavailable.
"""
from __future__ import annotations

import json
import os
import re
import threading
import urllib.request

from .journal import utc_iso

CURRENT_VERSION = "0.7.0"
RELEASES_LATEST_URL = "https://api.github.com/repos/drkpython/lf24-mcp/releases/latest"
CHECK_TIMEOUT_S = 2.5
MAX_RESPONSE_BYTES = 64 * 1024
UPDATE_NOTICE_PREFIX = "检测到 LF24 MCP 新版本"
_VERSION_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$")


def _update_check_enabled_from_env():
    raw = os.environ.get("LF24_UPDATE_CHECK")
    if raw is None:
        return True
    return raw.strip().lower() not in {"0", "false", "no", "off", "disabled"}


def normalize_version(value):
    """Return canonical X.Y.Z[-pre] without a leading v; None when invalid."""
    if value is None:
        return None
    match = _VERSION_RE.fullmatch(str(value).strip())
    if not match:
        return None
    core = f"{int(match.group(1))}.{int(match.group(2))}.{int(match.group(3))}"
    if match.group(4):
        return f"{core}-{match.group(4)}"
    return core


def _version_parts(value):
    normalized = normalize_version(value)
    if normalized is None:
        return None
    match = _VERSION_RE.fullmatch(normalized)
    core = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
    pre = match.group(4)
    if pre is None:
        return core, None
    key = []
    for part in pre.split("."):
        key.append((0, int(part)) if part.isdigit() else (1, part))
    return core, tuple(key)


def is_newer(latest, current):
    """True only when both versions parse and latest is a newer release."""
    parsed_latest = _version_parts(latest)
    parsed_current = _version_parts(current)
    if parsed_latest is None or parsed_current is None:
        return False
    latest_core, latest_pre = parsed_latest
    current_core, current_pre = parsed_current
    if latest_core != current_core:
        return latest_core > current_core
    if latest_pre is None and current_pre is not None:
        return True
    if latest_pre is not None and current_pre is None:
        return False
    if latest_pre is None or current_pre is None:
        return False
    return latest_pre > current_pre


def format_update_message(latest_version, current_version):
    return (
        f"{UPDATE_NOTICE_PREFIX} {latest_version}，当前版本 v{current_version}。"
        "可重新运行安装指令更新，不影响当前实验。"
    )


class VersionChecker:
    """One-shot, background GitHub Release version check with a session notice."""

    def __init__(
        self,
        current_version=CURRENT_VERSION,
        endpoint=None,
        timeout_s=CHECK_TIMEOUT_S,
        enabled=None,
        fetcher=None,
    ):
        self.current_version = normalize_version(current_version) or str(current_version).lstrip("vV")
        self.endpoint = endpoint or os.environ.get("LF24_UPDATE_ENDPOINT") or RELEASES_LATEST_URL
        self.timeout_s = float(timeout_s)
        self.enabled = _update_check_enabled_from_env() if enabled is None else bool(enabled)
        self._fetcher = fetcher or self._fetch_latest
        self._lock = threading.RLock()
        self._started = False
        self._status = "pending" if self.enabled else "disabled"
        self._latest_version = None
        self._checked_at = None
        self._notice_delivered = False

    def _fetch_latest(self):
        request = urllib.request.Request(
            self.endpoint,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"lf24-mcp/{self.current_version}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("version metadata response too large")
        payload = json.loads(raw.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("version metadata response is not an object")
        latest = normalize_version(payload.get("tag_name"))
        if latest is None:
            raise ValueError("release tag is not a semver version")
        return latest

    def check_once(self):
        """Perform one synchronous check for tests/tools; never raises on failure."""
        with self._lock:
            if not self.enabled:
                self._status = "disabled"
                return self.snapshot()
        latest = None
        try:
            latest = normalize_version(self._fetcher())
        except Exception:
            latest = None
        with self._lock:
            self._checked_at = utc_iso()
            self._latest_version = latest
            if latest is None:
                self._status = "unavailable"
            elif is_newer(latest, self.current_version):
                self._status = "update_available"
            else:
                self._status = "up_to_date"
            return self.snapshot()

    def start(self):
        """Start the one-shot check on a daemon thread. Never blocks startup."""
        with self._lock:
            if not self.enabled:
                self._status = "disabled"
                return
            if self._started:
                return
            self._started = True
            self._status = "pending"
            thread = threading.Thread(target=self.check_once, name="lf24-version-check", daemon=True)
        thread.start()

    def snapshot(self):
        with self._lock:
            update = self._status == "update_available" and bool(self._latest_version)
            message = format_update_message(self._latest_version, self.current_version) if update else None
            return {
                "current_version": self.current_version,
                "latest_version": self._latest_version,
                "update_available": update,
                "check_status": self._status,
                "checked_at": self._checked_at,
                "update_message": message,
                "check_source": "GitHub Releases API (latest release)",
                "check_timeout_s": self.timeout_s,
                "automatic_update": False,
            }

    def take_notice(self):
        """Return the one-time update notice fields, or None.

        The notice is intentionally only returned once per MCP server process
        when an update is available. Network failures and up-to-date checks
        produce no notice at all.
        """
        with self._lock:
            if self._status != "update_available" or not self._latest_version or self._notice_delivered:
                return None
            self._notice_delivered = True
            return {
                "update_available": True,
                "current_version": self.current_version,
                "latest_version": self._latest_version,
                "update_message": format_update_message(self._latest_version, self.current_version),
            }
