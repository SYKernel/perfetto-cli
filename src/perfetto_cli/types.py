from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import Any, Callable


class ExitCode(enum.IntEnum):
    SUCCESS = 0
    USER_ERROR = 1
    QUERY_FAILED = 2
    INTERNAL_ERROR = 3


@dataclass
class ErrorInfo:
    code: str
    message: str
    details: str | None = None


@dataclass
class CommandResult:
    process_name: str
    trace_path: str
    success: bool
    result: dict[str, Any]
    error: ErrorInfo | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "processName": self.process_name,
            "tracePath": self.trace_path,
            "success": self.success,
            "result": self.result,
        }
        if self.error is not None:
            d["error"] = {
                "code": self.error.code,
                "message": self.error.message,
            }
            if self.error.details:
                d["error"]["details"] = self.error.details
        return d


@dataclass
class TableColumn:
    key: str
    label: str
    align: str = "left"


@dataclass
class RenderConfig:
    table_columns: list[TableColumn] = field(default_factory=list)
    text_renderer: Callable[[dict[str, Any]], str] | None = None
