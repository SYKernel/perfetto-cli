from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path

from perfetto_cli.core.adb import is_process_running

SESSION_DIR = Path.home() / ".perfetto-cli"
SESSION_FILE = SESSION_DIR / "trace-session.json"


@dataclass
class TraceSession:
    pid: int
    serial: str
    device_trace_path: str
    start_time: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> TraceSession:
        return cls(
            pid=d["pid"],
            serial=d["serial"],
            device_trace_path=d["device_trace_path"],
            start_time=d["start_time"],
        )

    @classmethod
    def create(cls, pid: int, serial: str, device_trace_path: str) -> TraceSession:
        return cls(
            pid=pid,
            serial=serial,
            device_trace_path=device_trace_path,
            start_time=datetime.now().isoformat(),
        )


def save_session(session: TraceSession) -> None:
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    SESSION_FILE.write_text(json.dumps(session.to_dict(), indent=2))


def load_session() -> TraceSession | None:
    if not SESSION_FILE.exists():
        return None
    try:
        data = json.loads(SESSION_FILE.read_text())
        return TraceSession.from_dict(data)
    except (json.JSONDecodeError, KeyError):
        return None


def clear_session() -> None:
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()


def is_session_active(session: TraceSession) -> bool:
    return is_process_running(session.pid, serial=session.serial)
