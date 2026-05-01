from __future__ import annotations

import click

from perfetto_cli.types import CommandResult, ErrorInfo, RenderConfig, TableColumn


def _binder_profile_text(result: dict) -> str:
    txns = result.get("transactions") or result.get("aggregates") or []
    if not txns:
        return "No binder transactions matching filters."
    lines = [f"Binder Transactions: {result.get('totalCount')}"]
    for t in txns[:15]:
        if t.get("txn_count") is not None:
            lines.append(
                f"  {t.get('aidl_name') or t.get('server_process')}: {t.get('txn_count')} txns, avg {(t.get('avg_client_latency_ms') or 0):.1f}ms"
            )
        else:
            lines.append(
                f"  [{t.get('latency_severity')}] {t.get('aidl_name', 'N/A')} → {t.get('server_process')}: {(t.get('client_latency_ms') or 0):.1f}ms"
            )
    return "\n".join(lines)


binder_profile_render = RenderConfig(
    table_columns=[
        TableColumn("latency_severity", "Severity"),
        TableColumn("aidl_name", "AIDL"),
        TableColumn("server_process", "Server"),
        TableColumn("client_latency_ms", "Client (ms)", "right"),
        TableColumn("server_latency_ms", "Server (ms)", "right"),
        TableColumn("overhead_ms", "Overhead (ms)", "right"),
    ],
    text_renderer=_binder_profile_text,
)


def _handle_binder_error(app: object, process_name: str, e: Exception) -> None:
    msg = str(e)
    if (
        "android_binder_txns" in msg
        or "android.binder" in msg
        or "no such" in msg.lower()
    ):
        app.output(
            CommandResult(  # type: ignore[attr-defined]
                process_name=process_name,
                trace_path=app.trace,  # type: ignore[attr-defined]
                success=False,
                error=ErrorInfo(
                    "BINDER_DATA_UNAVAILABLE",
                    "Binder data not available in this trace.",
                    msg,
                ),
                result={},
            ),
            binder_profile_render,
        )
    else:
        raise e


@click.group("binder")
def binder() -> None:
    """Binder IPC Analysis"""


@binder.command("profile")
@click.option("--min-latency", default="10", help="Min client latency (ms)")
@click.option("--group-by", default=None, help="Aggregate: aidl|server_process")
@click.pass_context
def binder_profile(ctx: click.Context, min_latency: str, group_by: str | None) -> None:
    """Binder transaction profiling"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")
    min_lat_ms = float(min_latency)

    if group_by == "aidl":
        sql = f"""
            INCLUDE PERFETTO MODULE android.binder;
            WITH binder_analysis AS (
              SELECT binder_txn_id, client_process, server_process, aidl_name, method_name,
                     client_dur, server_dur, is_main_thread
              FROM android_binder_txns
              WHERE (client_process = '{safe_proc}' OR server_process = '{safe_proc}')
                AND client_dur >= {min_lat_ms} * 1e6
            )
            SELECT aidl_name, method_name, COUNT(*) as txn_count,
                   CAST(AVG(client_dur)/1e6 AS REAL) as avg_client_latency_ms,
                   CAST(AVG(server_dur)/1e6 AS REAL) as avg_server_latency_ms,
                   CAST(AVG(client_dur - server_dur)/1e6 AS REAL) as avg_overhead_ms,
                   SUM(CASE WHEN is_main_thread THEN 1 ELSE 0 END) as main_thread_txn_count
            FROM binder_analysis GROUP BY aidl_name, method_name ORDER BY avg_client_latency_ms DESC;
        """
        try:
            rows = tp.query(sql)
            app.output(
                CommandResult(
                    process_name=process_name,
                    trace_path=app.trace,
                    success=True,
                    result={
                        "totalCount": len(rows),
                        "aggregates": rows,
                        "filters": {
                            "process_filter": process_name,
                            "min_latency_ms": min_lat_ms,
                            "group_by": "aidl",
                        },
                    },
                ),
                binder_profile_render,
            )
        except Exception as e:
            _handle_binder_error(app, process_name, e)

    elif group_by == "server_process":
        sql = f"""
            INCLUDE PERFETTO MODULE android.binder;
            WITH binder_analysis AS (
              SELECT client_process, server_process, client_dur, server_dur, is_main_thread
              FROM android_binder_txns
              WHERE (client_process = '{safe_proc}' OR server_process = '{safe_proc}')
                AND client_dur >= {min_lat_ms} * 1e6
            )
            SELECT server_process, COUNT(*) as txn_count,
                   CAST(AVG(client_dur)/1e6 AS REAL) as avg_client_latency_ms,
                   CAST(AVG(server_dur)/1e6 AS REAL) as avg_server_latency_ms,
                   CAST(AVG(client_dur - server_dur)/1e6 AS REAL) as avg_overhead_ms,
                   SUM(CASE WHEN is_main_thread THEN 1 ELSE 0 END) as main_thread_txn_count
            FROM binder_analysis GROUP BY server_process ORDER BY avg_client_latency_ms DESC;
        """
        try:
            rows = tp.query(sql)
            app.output(
                CommandResult(
                    process_name=process_name,
                    trace_path=app.trace,
                    success=True,
                    result={
                        "totalCount": len(rows),
                        "aggregates": rows,
                        "filters": {
                            "process_filter": process_name,
                            "min_latency_ms": min_lat_ms,
                            "group_by": "server_process",
                        },
                    },
                ),
                binder_profile_render,
            )
        except Exception as e:
            _handle_binder_error(app, process_name, e)

    else:
        sql = f"""
            INCLUDE PERFETTO MODULE android.binder;
            WITH binder_analysis AS (
              SELECT binder_txn_id, client_process, server_process, aidl_name, method_name,
                     client_ts, client_dur, server_dur, is_main_thread, is_sync
              FROM android_binder_txns
              WHERE (client_process = '{safe_proc}' OR server_process = '{safe_proc}')
                AND client_dur >= {min_lat_ms} * 1e6
            )
            SELECT ba.client_process, ba.server_process, ba.aidl_name, ba.method_name,
                   CAST(ba.client_dur / 1e6 AS REAL) as client_latency_ms,
                   CAST(ba.server_dur / 1e6 AS REAL) as server_latency_ms,
                   CAST((ba.client_dur - ba.server_dur) / 1e6 AS REAL) as overhead_ms,
                   CAST((ba.client_dur - ba.server_dur) AS REAL) / NULLIF(ba.client_dur, 0) AS overhead_ratio,
                   ba.is_main_thread, ba.is_sync,
                   CASE WHEN ba.client_dur > 100e6 AND ba.is_main_thread THEN 'CRITICAL'
                        WHEN ba.client_dur > 50e6 THEN 'HIGH' WHEN ba.client_dur > 20e6 THEN 'MEDIUM' ELSE 'LOW' END as latency_severity
            FROM binder_analysis ba ORDER BY ba.client_dur DESC;
        """
        try:
            rows = tp.query(sql)
            app.output(
                CommandResult(
                    process_name=process_name,
                    trace_path=app.trace,
                    success=True,
                    result={
                        "totalCount": len(rows),
                        "transactions": rows,
                        "filters": {
                            "process_filter": process_name,
                            "min_latency_ms": min_lat_ms,
                            "group_by": None,
                        },
                    },
                ),
                binder_profile_render,
            )
        except Exception as e:
            _handle_binder_error(app, process_name, e)
