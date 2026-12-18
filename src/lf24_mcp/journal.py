"""Append-only local lab journal for actual MCP interactions.

The journal is intentionally simple: one JSON object per line, grouped by UTC
date. It records tool calls made by MCP and optional free-text notes written by
an agent. It is not a validated ELN/GLP system and does not observe changes made
outside this MCP process.
"""
from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import secrets
import time

from filelock import FileLock, Timeout as FileLockTimeout

from .errors import JournalError


def utc_now_ns():
    return time.time_ns()


def utc_iso(ns=None):
    """RFC3339 UTC with nanosecond precision; the only absolute time format stored."""
    if ns is None:
        ns = time.time_ns()
    seconds, nanos = divmod(int(ns), 1_000_000_000)
    base = datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f"{base}.{nanos:09d}Z"


def new_event_id(ns=None):
    if ns is None:
        ns = time.time_ns()
    seconds, nanos = divmod(int(ns), 1_000_000_000)
    base = datetime.fromtimestamp(seconds, tz=timezone.utc).strftime("%Y%m%dT%H%M%S")
    return f"{base}.{nanos:09d}Z-{secrets.token_hex(3)}"


def new_session_id():
    return f"sess-{utc_iso()[:19].replace('-', '').replace(':', '')}-{secrets.token_hex(3)}"


class Journal:
    """Read/append JSONL events under <state_dir>/journal."""

    def __init__(self, state_dir):
        self.directory = Path(state_dir) / "journal"
        self.directory.mkdir(parents=True, exist_ok=True)
        self._lock = FileLock(str(self.directory / ".append.lock"), thread_local=False)

    @contextmanager
    def _locked(self):
        try:
            self._lock.acquire(timeout=2)
        except FileLockTimeout as exc:
            raise JournalError("实验日志正被另一个进程写入，请稍后重试") from exc
        try:
            yield
        finally:
            self._lock.release()

    def append(self, event):
        """Append one event durably. Raises JournalError instead of silently losing it."""
        try:
            line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise JournalError(f"日志事件无法序列化：{exc}") from exc
        day = event["ts_utc"][:10].replace("-", "")
        path = self.directory / f"{day}.jsonl"
        try:
            with self._locked():
                with path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(line + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
        except JournalError:
            raise
        except OSError as exc:
            raise JournalError(f"写入实验日志失败：{exc}") from exc
        return event

    def _read_all(self):
        events = []
        malformed = 0
        for path in sorted(self.directory.glob("*.jsonl")):
            try:
                with path.open("r", encoding="utf-8") as handle:
                    for line in handle:
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line)
                        except (TypeError, ValueError):
                            malformed += 1
                            continue
                        if isinstance(event, dict) and event.get("event_id"):
                            events.append(event)
                        else:
                            malformed += 1
            except OSError as exc:
                raise JournalError(f"读取实验日志失败：{exc}") from exc
        return events, malformed

    def read(self, limit=20, before_event_id=None, device_id=None, include_results=True):
        """Return the newest matching events in chronological order.

        `before_event_id` pages backwards: it selects events strictly before that
        event in append order. The returned `next_before_event_id` is the cursor
        for the next older page.
        """
        with self._locked():
            events, malformed = self._read_all()
        if before_event_id is not None:
            index = next(
                (i for i, event in enumerate(events) if event.get("event_id") == before_event_id),
                None,
            )
            if index is None:
                raise JournalError(
                    "找不到 before_event_id 对应的日志事件；它可能不在当前保留的日志文件中。",
                    before_event_id=before_event_id,
                )
            events = events[:index]
        if device_id is not None:
            events = [event for event in events if event.get("device_id") == device_id]
        total_matching = len(events)
        selected = events[-limit:]
        if not include_results:
            selected = [{k: v for k, v in event.items() if k != "result"} for event in selected]
        has_more = total_matching > len(selected)
        return {
            "ok": True,
            "count": len(selected),
            "total_matching": total_matching,
            "has_more": has_more,
            "next_before_event_id": selected[0]["event_id"] if has_more and selected else None,
            "events": selected,
            "journal_dir": str(self.directory),
            "malformed_lines": malformed,
            "time_basis": "ts_utc is UTC RFC3339; session_elapsed_ms/duration_ms use monotonic clock; order is JSONL append order",
            "note": "This is the local MCP interaction journal, not an ELN. External changes are not observed unless recorded through MCP; free-text notes are self-declared.",
        }

    def append_note(self, session_id, session_elapsed_ms, text, tags=None, device_id=None):
        now_ns = utc_now_ns()
        event = {
            "event_id": new_event_id(now_ns),
            "ts_utc": utc_iso(now_ns),
            "ts_unix_ns": now_ns,
            "session_id": session_id,
            "session_elapsed_ms": int(session_elapsed_ms),
            "kind": "note",
            "source": "agent",
            "device_id": device_id,
            "tags": list(tags or []),
            "text": text,
        }
        return self.append(event)
