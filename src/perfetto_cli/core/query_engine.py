from __future__ import annotations

from typing import Any

from perfetto_cli.core.trace_processor import TraceProcessorWrapper
from perfetto_cli.utils.sql_helpers import is_valid_perfetto_sql


def execute_query(tp: TraceProcessorWrapper, sql: str) -> list[dict[str, Any]]:
    ok, reason = is_valid_perfetto_sql(sql)
    if not ok:
        raise ValueError(f"Invalid SQL: {reason}")
    return tp.query(sql)


def execute_with_fallback(
    tp: TraceProcessorWrapper,
    primary_sql: str,
    fallback_sql: str,
) -> list[dict[str, Any]]:
    try:
        return execute_query(tp, primary_sql)
    except Exception:
        return execute_query(tp, fallback_sql)
