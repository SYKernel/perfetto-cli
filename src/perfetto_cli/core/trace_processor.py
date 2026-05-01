from __future__ import annotations

import socket
from typing import Any


def _patch_localhost_resolution() -> None:
    """Patch PlatformDelegate to use 127.0.0.1 when localhost is unresolvable."""
    try:
        socket.getaddrinfo("localhost", None)
        return
    except socket.gaierror:
        pass

    from perfetto.trace_processor.platform import PlatformDelegate

    _original = PlatformDelegate.get_bind_addr

    def _patched(self, port: int):  # type: ignore[no-untyped-def]
        addr, p = _original(self, port)
        if addr == "localhost":
            return "127.0.0.1", p
        return addr, p

    PlatformDelegate.get_bind_addr = _patched  # type: ignore[assignment]


class TraceProcessorWrapper:
    """Wraps the perfetto Python TraceProcessor API."""

    def __init__(self, trace_path: str, tp_path: str | None = None):
        from perfetto.trace_processor import TraceProcessor
        from perfetto.trace_processor.api import TraceProcessorConfig

        _patch_localhost_resolution()

        config = TraceProcessorConfig(
            bin_path=tp_path,
            load_timeout=30,
        )
        self._tp = TraceProcessor(file_path=trace_path, config=config)

    def query(self, sql: str) -> list[dict[str, Any]]:
        result = self._tp.query(sql)
        rows: list[dict[str, Any]] = []
        for row in result:
            rows.append(self._normalize_row(row))
        return rows

    def close(self) -> None:
        if self._tp is not None:
            self._tp.close()
            self._tp = None  # type: ignore[assignment]

    def __enter__(self) -> TraceProcessorWrapper:
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()

    @staticmethod
    def _normalize_row(row: Any) -> dict[str, Any]:
        if isinstance(row, dict):
            return {k: _normalize_value(v) for k, v in row.items()}
        # QueryResultIterator returns named-tuple-like rows
        d: dict[str, Any] = {}
        for col in row.column_names if hasattr(row, "column_names") else dir(row):
            if col.startswith("_"):
                continue
            try:
                d[col] = _normalize_value(getattr(row, col))
            except AttributeError:
                pass
        return d


def _normalize_value(val: Any) -> Any:
    if val is None:
        return None
    if isinstance(val, bytes):
        return val.hex()
    return val
