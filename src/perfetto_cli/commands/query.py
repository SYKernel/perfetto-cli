from __future__ import annotations

import math

import click

from perfetto_cli.types import CommandResult, ErrorInfo, RenderConfig, TableColumn
from perfetto_cli.utils.sql_helpers import (
    is_valid_perfetto_sql,
    detect_last_statement_type,
    split_statements,
)


def _query_sql_text(result: dict) -> str:
    rows = result.get("rows") or []
    cols = result.get("columns") or []
    if not rows:
        return f"Query returned no rows. ({result.get('scriptStatementCount')} statement(s), last: {result.get('lastStatementType')})"
    lines = [f"Query Results: {result.get('rowCount')} rows, {len(cols)} columns"]
    for row in rows[:20]:
        lines.append("  " + ", ".join(f"{c}={row.get(c, 'NULL')}" for c in cols))
    if len(rows) > 20:
        lines.append(f"  ... and {len(rows) - 20} more")
    return "\n".join(lines)


query_sql_render = RenderConfig(text_renderer=_query_sql_text)


def _find_slices_text(result: dict) -> str:
    aggs = result.get("aggregates") or []
    examples = result.get("examples") or []
    filters = result.get("filters") or {}
    if not aggs:
        return f"No slices found matching pattern: {filters.get('pattern')}"
    lines = [f"Slice Search Results: {len(aggs)} unique names"]
    for a in aggs[:15]:
        lines.append(
            f"  {a.get('name')} ({a.get('count')}x): avg={(a.get('avgMs') or 0):.1f}ms, max={(a.get('maxMs') or 0):.1f}ms"
        )
    if examples:
        lines.append(f"  Top Examples ({len(examples)}):")
        for e in examples[:5]:
            lines.append(
                f"    {(e.get('dur_ms') or 0):.1f}ms @ {e.get('ts_ms')}ms [{e.get('process_name', 'unknown')}]"
            )
    return "\n".join(lines)


find_slices_render = RenderConfig(
    table_columns=[
        TableColumn("name", "Slice Name"),
        TableColumn("count", "Count", "right"),
        TableColumn("avgMs", "Avg (ms)", "right"),
        TableColumn("p50Ms", "P50 (ms)", "right"),
        TableColumn("p90Ms", "P90 (ms)", "right"),
        TableColumn("maxMs", "Max (ms)", "right"),
    ],
    text_renderer=_find_slices_text,
)


def _slice_info_text(result: dict) -> str:
    summary = result.get("durationSummary") or {}
    examples = result.get("examples") or []
    others = result.get("otherSlices") or []
    lines = [
        f'Slice Info: "{result.get("sliceName")}" ({result.get("totalCount")} occurrences)'
    ]
    if summary:
        lines.append(
            f"  Duration: min={(summary.get('minMs') or 0):.2f}ms, avg={(summary.get('avgMs') or 0):.2f}ms, max={(summary.get('maxMs') or 0):.2f}ms"
        )
    if examples:
        lines.append(f"  Top {min(5, len(examples))} by duration:")
        for e in examples[:5]:
            lines.append(
                f"    {(e.get('dur_ms') or 0):.1f}ms @ {e.get('ts_ms')}ms [{e.get('thread_name', 'N/A')}]"
            )
    if others:
        lines.append(f"  Similar: {', '.join(others[:5])}")
    return "\n".join(lines)


slice_info_render = RenderConfig(text_renderer=_slice_info_text)


@click.group("query")
def query() -> None:
    """Query & Search"""


@query.command("sql")
@click.option("--query", "sql_query", default=None, help="SQL query string")
@click.option("--file", "sql_file", default=None, help="Read SQL from file")
@click.pass_context
def query_sql(ctx: click.Context, sql_query: str | None, sql_file: str | None) -> None:
    """Execute arbitrary PerfettoSQL"""
    from perfetto_cli.cli import require_trace, AppContext
    import sys

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = app.process

    if sql_query:
        sql = sql_query
    elif sql_file:
        with open(sql_file) as f:
            sql = f.read()
    else:
        click.echo("Error: --query or --file is required", err=True)
        sys.exit(1)

    ok, reason = is_valid_perfetto_sql(sql)
    if not ok:
        app.output(
            CommandResult(
                process_name=process_name or "not-specified",
                trace_path=app.trace,
                success=False,
                error=ErrorInfo("INVALID_QUERY", reason or ""),
                result={"query": sql},
            ),
            query_sql_render,
        )
        return

    try:
        rows = tp.query(sql)
        columns = list(rows[0].keys()) if rows else []
        stmt_count = len(split_statements(sql))
        last_type = detect_last_statement_type(sql)

        app.output(
            CommandResult(
                process_name=process_name or "not-specified",
                trace_path=app.trace,
                success=True,
                result={
                    "query": sql,
                    "columns": columns,
                    "rows": rows,
                    "rowCount": len(rows),
                    "scriptStatementCount": stmt_count,
                    "lastStatementType": last_type,
                    "returnsRows": len(columns) > 0,
                },
            ),
            query_sql_render,
        )
    except Exception as e:
        app.output(
            CommandResult(
                process_name=process_name or "not-specified",
                trace_path=app.trace,
                success=False,
                error=ErrorInfo("QUERY_FAILED", str(e)),
                result={"query": sql},
            ),
            query_sql_render,
        )


@query.command("find-slices")
@click.option("--pattern", required=True, help="Slice name pattern")
@click.option("--match-mode", default="contains", help="contains|exact|glob")
@click.option("--limit", default="20", help="Max example results")
@click.pass_context
def find_slices(ctx: click.Context, pattern: str, match_mode: str, limit: str) -> None:
    """Search slices by pattern"""
    from perfetto_cli.cli import require_trace, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = app.process
    safe_pattern = pattern.replace("'", "''")
    lim = min(500, max(1, int(limit) if limit.isdigit() else 20))

    if match_mode == "exact":
        name_filter = f"UPPER(s.name) = UPPER('{safe_pattern}')"
    elif match_mode == "glob":
        name_filter = f"s.name GLOB '{safe_pattern}'"
    else:
        name_filter = f"UPPER(s.name) LIKE UPPER('%{safe_pattern}%')"

    proc_filter = (
        f"AND UPPER(p.name) LIKE UPPER('%{(process_name or '').replace(chr(39), chr(39) * 2)}%')"
        if process_name
        else ""
    )

    base_cte = f"""
        WITH slice_rows AS (
          SELECT s.id, s.ts, s.dur, s.depth, s.category, s.track_id, s.name AS slice_name,
                 tr.name AS track_name, th.name AS thread_name, th.tid, th.is_main_thread,
                 p.name AS process_name, p.pid
          FROM slice s JOIN track tr ON s.track_id = tr.id
          LEFT JOIN thread_track ttr ON s.track_id = ttr.id
          LEFT JOIN thread th ON ttr.utid = th.utid
          LEFT JOIN process_track pt ON s.track_id = pt.id
          LEFT JOIN process p ON COALESCE(th.upid, pt.upid) = p.upid
          WHERE {name_filter} {proc_filter}
        )
    """

    notes: list[str] = []
    aggregates: list[dict] = []
    try:
        agg_sql = f"""{base_cte}
            SELECT slice_name AS name, COUNT(*) AS total_count, MIN(dur) AS min_dur_ns,
                   AVG(dur) AS avg_dur_ns, MAX(dur) AS max_dur_ns
            FROM slice_rows GROUP BY slice_name ORDER BY total_count DESC"""
        rows = tp.query(agg_sql)
        aggregates = [
            {
                "name": r.get("name"),
                "count": r.get("total_count"),
                "minMs": (r["min_dur_ns"] / 1e6)
                if r.get("min_dur_ns") is not None
                else None,
                "avgMs": (r["avg_dur_ns"] / 1e6)
                if r.get("avg_dur_ns") is not None
                else None,
                "maxMs": (r["max_dur_ns"] / 1e6)
                if r.get("max_dur_ns") is not None
                else None,
                "p50Ms": None,
                "p90Ms": None,
                "p99Ms": None,
            }
            for r in rows
        ]
    except Exception as e:
        notes.append(f"Aggregate query failed: {e}")

    examples: list[dict] = []
    try:
        ex_sql = f"""{base_cte}
            SELECT id AS slice_id, CAST(ts / 1e6 AS INT) AS ts_ms, CAST((ts + dur) / 1e6 AS INT) AS end_ts_ms,
                   CAST(dur / 1e6 AS REAL) AS dur_ms, depth, category, track_name,
                   thread_name, tid, is_main_thread, process_name, pid
            FROM slice_rows ORDER BY dur DESC LIMIT {lim}"""
        examples = tp.query(ex_sql)
    except Exception as e:
        notes.append(f"Examples query failed: {e}")

    app.output(
        CommandResult(
            process_name=process_name or "not-specified",
            trace_path=app.trace,
            success=True,
            result={
                "matchMode": match_mode,
                "filters": {
                    "processName": process_name,
                    "pattern": pattern,
                    "limit": lim,
                },
                "aggregates": aggregates,
                "examples": examples,
                "notes": notes,
            },
        ),
        find_slices_render,
    )


@query.command("slice-info")
@click.option("--name", required=True, help="Exact slice name")
@click.pass_context
def slice_info(ctx: click.Context, name: str) -> None:
    """Get slice detailed info"""
    from perfetto_cli.cli import require_trace, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = app.process
    safe_name = name.replace("'", "''")

    total_count = 0
    min_ms = avg_ms = max_ms = None
    earliest_ms = latest_ms = span_ms = None

    try:
        summ_sql = f"""SELECT COUNT(*) AS total_count, MIN(dur) AS min_dur_ns, AVG(dur) AS avg_dur_ns,
                              MAX(dur) AS max_dur_ns, MIN(ts) AS earliest_ts_ns, MAX(ts) AS latest_ts_ns
                       FROM slice WHERE UPPER(name) = UPPER('{safe_name}')"""
        rows = tp.query(summ_sql)
        if rows:
            r = rows[0]
            total_count = r.get("total_count") or 0
            min_ms = r["min_dur_ns"] / 1e6 if r.get("min_dur_ns") is not None else None
            avg_ms = r["avg_dur_ns"] / 1e6 if r.get("avg_dur_ns") is not None else None
            max_ms = r["max_dur_ns"] / 1e6 if r.get("max_dur_ns") is not None else None
            earliest_ms = (
                r["earliest_ts_ns"] / 1e6
                if r.get("earliest_ts_ns") is not None
                else None
            )
            latest_ms = (
                r["latest_ts_ns"] / 1e6 if r.get("latest_ts_ns") is not None else None
            )
            span_ms = (
                (latest_ms - earliest_ms)
                if earliest_ms is not None and latest_ms is not None
                else None
            )
    except Exception:
        pass

    examples: list[dict] = []
    try:
        ex_sql = f"""
            WITH candidates AS (
              SELECT s.id, s.ts, s.dur, s.depth, s.category, s.track_id
              FROM slice s WHERE UPPER(s.name) = UPPER('{safe_name}')
            )
            SELECT c.id AS slice_id, CAST(c.ts / 1e6 AS INT) AS ts_ms, CAST((c.ts + c.dur) / 1e6 AS INT) AS end_ts_ms,
                   CAST(c.dur / 1e6 AS REAL) AS dur_ms, c.depth, c.category, tr.name AS track_name,
                   th.name AS thread_name, th.tid, th.is_main_thread, p.name AS process_name, p.pid
            FROM candidates c JOIN track tr ON c.track_id = tr.id
            LEFT JOIN thread_track ttr ON c.track_id = ttr.id LEFT JOIN thread th ON ttr.utid = th.utid
            LEFT JOIN process_track pt ON c.track_id = pt.id LEFT JOIN process p ON COALESCE(th.upid, pt.upid) = p.upid
            ORDER BY c.dur DESC LIMIT 50"""
        examples = tp.query(ex_sql)
    except Exception:
        pass

    other_slices: list[str] = []
    try:
        other_sql = f"""SELECT name, COUNT(*) AS cnt FROM slice
                        WHERE UPPER(name) LIKE UPPER('%{safe_name}%')
                        GROUP BY name ORDER BY cnt DESC LIMIT 20"""
        rows = tp.query(other_sql)
        other_slices = [r.get("name") for r in rows if r.get("name")]
    except Exception:
        pass

    app.output(
        CommandResult(
            process_name=process_name or "not-specified",
            trace_path=app.trace,
            success=True,
            result={
                "sliceName": name,
                "totalCount": total_count,
                "durationSummary": {"minMs": min_ms, "avgMs": avg_ms, "maxMs": max_ms},
                "timeBounds": {
                    "earliestTsMs": math.floor(earliest_ms)
                    if earliest_ms is not None
                    else None,
                    "latestTsMs": math.floor(latest_ms)
                    if latest_ms is not None
                    else None,
                    "spanMs": span_ms,
                },
                "examples": examples,
                "otherSlices": other_slices,
            },
        ),
        slice_info_render,
    )
