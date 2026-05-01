from __future__ import annotations

import click

from perfetto_cli.types import CommandResult, ErrorInfo, RenderConfig, TableColumn


def _memory_leak_text(result: dict) -> str:
    growth = result.get("growth") or {}
    classes = result.get("suspiciousClasses") or []
    lines = ["Memory Leak Analysis"]
    if growth:
        avg_r = growth.get("avgGrowthRateMbPerMin")
        max_r = growth.get("maxGrowthRateMbPerMin")
        lines.append(
            f"  Avg Growth Rate:    {avg_r:.2f} MB/min"
            if avg_r is not None
            else "  Avg Growth Rate:    N/A"
        )
        lines.append(
            f"  Max Growth Rate:    {max_r:.2f} MB/min"
            if max_r is not None
            else "  Max Growth Rate:    N/A"
        )
        lines.append(f"  Leak Indicators:    {growth.get('leakIndicatorCount')}")
    if classes:
        lines.append("  Suspicious Classes:")
        for c in classes[:10]:
            lines.append(
                f"    {c.get('type_name')}: {(c.get('dominated_size_mb') or 0):.1f}MB ({c.get('obj_count')} objs)"
            )
    return "\n".join(lines)


memory_leak_render = RenderConfig(text_renderer=_memory_leak_text)


def _memory_heap_text(result: dict) -> str:
    classes = result.get("classes") or []
    if not classes:
        return "No heap graph data available."
    lines = ["Heap Dominator Tree Analysis"]
    for c in classes:
        lines.append(
            f"  [{c.get('memory_impact')}] {c.get('display_name')}: {(c.get('total_size_mb') or 0):.1f}MB ({c.get('instance_count')} instances)"
        )
    return "\n".join(lines)


memory_heap_render = RenderConfig(
    table_columns=[
        TableColumn("memory_impact", "Impact"),
        TableColumn("display_name", "Class"),
        TableColumn("total_size_mb", "Total (MB)", "right"),
        TableColumn("instance_count", "Instances", "right"),
    ],
    text_renderer=_memory_heap_text,
)


@click.group("memory")
def memory() -> None:
    """Memory Analysis"""


@memory.command("leak")
@click.option("--growth-threshold", default="5", help="Growth rate threshold (MB/min)")
@click.option("--duration", default="60000", help="Analysis duration (ms)")
@click.pass_context
def memory_leak(ctx: click.Context, growth_threshold: str, duration: str) -> None:
    """Detect memory leak patterns"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")
    threshold = float(growth_threshold)
    duration_ms = float(duration)
    notes: list[str] = []

    growth_summary: dict = {
        "avgGrowthRateMbPerMin": None,
        "maxGrowthRateMbPerMin": None,
        "sampleCount": 0,
        "leakIndicatorCount": 0,
    }
    try:
        sql = f"""
            WITH memory_snapshots AS (
              SELECT c.ts, c.value / 1024.0 / 1024.0 AS heap_size_mb,
                     LAG(c.value) OVER (ORDER BY c.ts) AS prev_value,
                     LAG(c.ts) OVER (ORDER BY c.ts) AS prev_ts
              FROM counter c JOIN process_counter_track pct ON c.track_id = pct.id
              JOIN process p ON pct.upid = p.upid
              WHERE p.name = '{safe_proc}' AND pct.name = 'mem.rss' AND c.ts <= {duration_ms} * 1e6
            ), growth_analysis AS (
              SELECT ts, heap_size_mb,
                     (heap_size_mb - prev_value / 1024.0 / 1024.0) / NULLIF((ts - prev_ts) / 1e9 / 60.0, 0) AS growth_rate_mb_per_min
              FROM memory_snapshots WHERE prev_value IS NOT NULL
            )
            SELECT COUNT(*) AS sample_count, AVG(growth_rate_mb_per_min) AS avg_growth_rate,
                   MAX(growth_rate_mb_per_min) AS max_growth_rate,
                   SUM(CASE WHEN growth_rate_mb_per_min > {threshold} THEN 1 ELSE 0 END) AS leak_indicator_count
            FROM growth_analysis;
        """
        rows = tp.query(sql)
        if rows:
            r = rows[0]
            growth_summary = {
                "avgGrowthRateMbPerMin": r.get("avg_growth_rate"),
                "maxGrowthRateMbPerMin": r.get("max_growth_rate"),
                "sampleCount": r.get("sample_count") or 0,
                "leakIndicatorCount": r.get("leak_indicator_count") or 0,
            }
        else:
            notes.append("No mem.rss samples found")
    except Exception as e:
        notes.append(f"growthAnalysis unavailable: {e}")

    suspicious_classes: list[dict] = []
    try:
        sql = f"""
            INCLUDE PERFETTO MODULE android.memory.heap_graph.class_aggregation;
            SELECT type_name, obj_count, size_bytes / 1024.0 / 1024.0 AS size_mb,
                   dominated_obj_count, dominated_size_bytes / 1024.0 / 1024.0 AS dominated_size_mb
            FROM android_heap_graph_class_aggregation
            WHERE upid = (SELECT upid FROM process WHERE name = '{safe_proc}' LIMIT 1)
            ORDER BY dominated_size_bytes DESC LIMIT 10;
        """
        suspicious_classes = tp.query(sql)
    except Exception as e:
        msg = str(e)
        if "android_heap_graph" in msg or "no such" in msg.lower():
            notes.append(
                "suspiciousClasses unavailable (heap graph module not present)"
            )
        else:
            notes.append(f"suspiciousClasses error: {e}")

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result={
                "growth": growth_summary,
                "suspiciousClasses": suspicious_classes,
                "filters": {
                    "process_name": process_name,
                    "growth_threshold_mb_per_min": threshold,
                    "analysis_duration_ms": duration_ms,
                },
                "notes": notes,
            },
        ),
        memory_leak_render,
    )


@memory.command("heap")
@click.option("--max-classes", default="20", help="Max classes to return")
@click.pass_context
def memory_heap(ctx: click.Context, max_classes: str) -> None:
    """Heap dominator tree analysis"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")
    limit = min(50, max(1, int(max_classes) if max_classes.isdigit() else 20))
    notes: list[str] = []

    primary_sql = f"""
        INCLUDE PERFETTO MODULE android.memory.heap_graph.dominator_tree;
        WITH latest_snapshot AS (
          SELECT MAX(graph_sample_ts) AS snapshot_ts FROM heap_graph_object
          WHERE upid = (SELECT upid FROM process WHERE name = '{safe_proc}' LIMIT 1)
        ), dominator_analysis AS (
          SELECT COALESCE(hgc.deobfuscated_name, hgc.name) AS display_name,
                 COUNT(hgo.id) AS instance_count,
                 SUM(hgo.self_size) / 1024.0 / 1024.0 AS total_self_size_mb,
                 SUM(hgo.native_size) / 1024.0 / 1024.0 AS total_native_size_mb,
                 AVG(hgo.reachability) AS avg_reachability, MIN(hgo.root_distance) AS min_root_distance
          FROM heap_graph_object hgo JOIN heap_graph_class hgc ON hgo.type_id = hgc.id
          WHERE hgo.graph_sample_ts = (SELECT snapshot_ts FROM latest_snapshot)
            AND hgo.upid = (SELECT upid FROM process WHERE name = '{safe_proc}' LIMIT 1)
          GROUP BY hgc.id ORDER BY total_self_size_mb DESC LIMIT {limit}
        )
        SELECT display_name, instance_count, CAST(total_self_size_mb AS REAL) AS self_size_mb,
               CAST(total_native_size_mb AS REAL) AS native_size_mb,
               CAST(total_self_size_mb + total_native_size_mb AS REAL) AS total_size_mb,
               avg_reachability, min_root_distance,
               CASE WHEN total_self_size_mb > 50 THEN 'CRITICAL' WHEN total_self_size_mb > 20 THEN 'WARNING' ELSE 'NORMAL' END AS memory_impact
        FROM dominator_analysis;
    """

    fallback_sql = f"""
        WITH latest_snapshot AS (
          SELECT MAX(graph_sample_ts) AS snapshot_ts FROM heap_graph_object
          WHERE upid = (SELECT upid FROM process WHERE name = '{safe_proc}' LIMIT 1)
        ), dominator_analysis AS (
          SELECT COALESCE(hgc.deobfuscated_name, hgc.name) AS display_name,
                 COUNT(hgo.id) AS instance_count,
                 SUM(hgo.self_size) / 1024.0 / 1024.0 AS total_self_size_mb
          FROM heap_graph_object hgo JOIN heap_graph_class hgc ON hgo.type_id = hgc.id
          WHERE hgo.graph_sample_ts = (SELECT snapshot_ts FROM latest_snapshot)
            AND hgo.upid = (SELECT upid FROM process WHERE name = '{safe_proc}' LIMIT 1)
          GROUP BY hgc.id ORDER BY total_self_size_mb DESC LIMIT {limit}
        )
        SELECT display_name, instance_count, CAST(total_self_size_mb AS REAL) AS self_size_mb,
               NULL AS native_size_mb, CAST(total_self_size_mb AS REAL) AS total_size_mb,
               NULL AS avg_reachability, NULL AS min_root_distance,
               CASE WHEN total_self_size_mb > 50 THEN 'CRITICAL' WHEN total_self_size_mb > 20 THEN 'WARNING' ELSE 'NORMAL' END AS memory_impact
        FROM dominator_analysis;
    """

    try:
        classes = tp.query(primary_sql)
    except Exception:
        try:
            classes = tp.query(fallback_sql)
            notes.append(
                "Reduced columns: native_size/reachability/root_distance unavailable"
            )
        except Exception as e2:
            app.output(
                CommandResult(
                    process_name=process_name,
                    trace_path=app.trace,
                    success=False,
                    error=ErrorInfo(
                        "HEAP_GRAPH_UNAVAILABLE",
                        "Heap graph data not available.",
                        str(e2),
                    ),
                    result={},
                ),
                memory_heap_render,
            )
            return

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result={
                "totalCount": len(classes),
                "classes": classes,
                "filters": {"process_name": process_name, "max_classes": limit},
                "notes": notes,
            },
        ),
        memory_heap_render,
    )
