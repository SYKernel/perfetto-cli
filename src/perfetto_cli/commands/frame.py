from __future__ import annotations

import click

from perfetto_cli.types import CommandResult, ErrorInfo, RenderConfig, TableColumn


def _frame_jank_text(result: dict) -> str:
    frames = result.get("frames") or []
    if not frames:
        return "No jank frames detected."
    lines = [f"Jank Frames: {result.get('totalCount')}"]
    for f in frames[:20]:
        lines.append(
            f"  [{f.get('jank_classification')}] {f.get('duration_ms')}ms @ {f.get('timestamp_ms')}ms - {f.get('jank_source')}"
        )
    if len(frames) > 20:
        lines.append(f"  ... and {len(frames) - 20} more")
    return "\n".join(lines)


frame_jank_render = RenderConfig(
    table_columns=[
        TableColumn("jank_classification", "Classification"),
        TableColumn("timestamp_ms", "Time (ms)", "right"),
        TableColumn("duration_ms", "Duration (ms)", "right"),
        TableColumn("jank_source", "Source"),
        TableColumn("jank_type", "Jank Type"),
    ],
    text_renderer=_frame_jank_text,
)


def _frame_summary_text(result: dict) -> str:
    lines = ["Frame Performance Summary"]
    lines.append(f"  Total Frames:   {result.get('total_frames')}")
    lines.append(f"  Jank Frames:    {result.get('jank_frames')}")
    jank_rate = result.get("jank_rate_percent")
    lines.append(
        f"  Jank Rate:      {jank_rate:.1f}%"
        if isinstance(jank_rate, (int, float))
        else "  Jank Rate:      ?%"
    )
    lines.append(f"  Rating:         {result.get('performance_rating')}")
    if result.get("avg_cpu_time_ms") is not None:
        lines.append(f"  Avg CPU Time:   {result['avg_cpu_time_ms']:.2f}ms")
    if result.get("p95_cpu_time_ms") is not None:
        lines.append(f"  P95 CPU Time:   {result['p95_cpu_time_ms']:.2f}ms")
    return "\n".join(lines)


frame_summary_render = RenderConfig(text_renderer=_frame_summary_text)


@click.group("frame")
def frame() -> None:
    """Frame Performance"""


@frame.command("jank")
@click.option("--threshold", default="16", help="Jank threshold in ms")
@click.option(
    "--severity", default=None, help="Filter by severity: JANK|BIG_JANK|HUGE_JANK"
)
@click.pass_context
def frame_jank(ctx: click.Context, threshold: str, severity: str | None) -> None:
    """Detect jank frames"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")
    thresh = float(threshold)
    sev_clause = (
        f"AND atl.jank_severity_type IN ('{(severity or '').replace(chr(39), chr(39) * 2)}')"
        if severity
        else ""
    )

    primary_sql = f"""
        INCLUDE PERFETTO MODULE android.frames.timeline;
        INCLUDE PERFETTO MODULE android.frames.per_frame_metrics;
        WITH frame_analysis AS (
          SELECT af.frame_id, af.ts, af.dur, af.process_name, afo.overrun,
                 atl.jank_type, atl.jank_severity_type, atl.layer_name,
                 afs.cpu_time, afs.ui_time, afs.was_jank, afs.was_big_jank, afs.was_huge_jank,
                 CASE WHEN android_is_sf_jank_type(atl.jank_type) THEN 'SurfaceFlinger'
                      WHEN android_is_app_jank_type(atl.jank_type) THEN 'Application' ELSE 'Unknown' END as jank_source
          FROM android_frames af
          LEFT JOIN android_frames_overrun afo USING(frame_id)
          LEFT JOIN actual_frame_timeline_slice atl ON af.ts = atl.ts AND af.process_name = atl.process_name
          LEFT JOIN android_frame_stats afs USING(frame_id)
          WHERE af.process_name = '{safe_proc}' AND af.dur > ({thresh} * 1e6) {sev_clause}
        )
        SELECT frame_id, CAST(ts / 1e6 AS INT) as timestamp_ms, CAST(dur / 1e6 AS REAL) as duration_ms,
               CAST(overrun / 1e6 AS REAL) as overrun_ms, jank_type, jank_severity_type, jank_source,
               CAST(cpu_time / 1e6 AS REAL) as cpu_time_ms, CAST(ui_time / 1e6 AS REAL) as ui_time_ms, layer_name,
               CASE WHEN was_huge_jank THEN 'HUGE_JANK' WHEN was_big_jank THEN 'BIG_JANK' WHEN was_jank THEN 'JANK' ELSE 'SMOOTH' END as jank_classification
        FROM frame_analysis ORDER BY dur DESC;
    """

    fallback_sql = f"""
        WITH frames AS (
          SELECT a.ts, a.dur, a.upid, a.layer_name, a.jank_type, a.jank_severity_type,
                 a.display_frame_token, a.surface_frame_token
          FROM actual_frame_timeline_slice a JOIN process p ON a.upid = p.upid
          WHERE p.name = '{safe_proc}' AND a.dur > ({thresh} * 1e6) {sev_clause.replace("atl.", "a.")}
        ), overrun_calc AS (
          SELECT f.*, (f.ts + f.dur) AS actual_end,
                 (SELECT e.ts + e.dur FROM expected_frame_timeline_slice e
                  WHERE ((f.surface_frame_token IS NOT NULL AND e.surface_frame_token = f.surface_frame_token)
                         OR (f.surface_frame_token IS NULL AND e.display_frame_token = f.display_frame_token))
                    AND e.upid = f.upid LIMIT 1) AS expected_end
          FROM frames f
        )
        SELECT COALESCE(surface_frame_token, display_frame_token) AS frame_id,
               CAST(ts / 1e6 AS INT) AS timestamp_ms, CAST(dur / 1e6 AS REAL) AS duration_ms,
               CAST((actual_end - expected_end) / 1e6 AS REAL) AS overrun_ms,
               jank_type, jank_severity_type,
               CASE WHEN jank_type LIKE 'SurfaceFlinger%' THEN 'SurfaceFlinger' WHEN jank_type LIKE 'App%' THEN 'Application' ELSE 'Unknown' END AS jank_source,
               NULL AS cpu_time_ms, NULL AS ui_time_ms, layer_name,
               CASE WHEN dur > 200e6 THEN 'HUGE_JANK' WHEN dur > 50e6 THEN 'BIG_JANK' WHEN dur > ({thresh} * 1e6) THEN 'JANK' ELSE 'SMOOTH' END AS jank_classification
        FROM overrun_calc ORDER BY dur DESC;
    """

    frames: list[dict] = []
    try:
        frames = tp.query(primary_sql)
    except Exception:
        try:
            frames = tp.query(fallback_sql)
        except Exception:
            pass

    if not frames:
        doframe_sql = f"""
            SELECT
              CAST(s.ts / 1e6 AS INT) AS timestamp_ms,
              CAST(s.dur / 1e6 AS REAL) AS duration_ms,
              NULL AS overrun_ms,
              NULL AS jank_type,
              NULL AS jank_severity_type,
              'Application' AS jank_source,
              NULL AS cpu_time_ms,
              NULL AS ui_time_ms,
              NULL AS layer_name,
              CASE WHEN s.dur > 200e6 THEN 'HUGE_JANK'
                   WHEN s.dur > 50e6 THEN 'BIG_JANK'
                   WHEN s.dur > ({thresh} * 1e6) THEN 'JANK'
                   ELSE 'SMOOTH' END AS jank_classification
            FROM slice s
            JOIN thread_track tt ON s.track_id = tt.id
            JOIN thread t ON tt.utid = t.utid
            JOIN process p ON t.upid = p.upid
            WHERE p.name GLOB '{safe_proc}'
              AND t.is_main_thread = 1
              AND s.name GLOB 'Choreographer#doFrame*'
              AND s.dur > ({thresh} * 1e6)
            ORDER BY s.dur DESC;
        """
        try:
            frames = tp.query(doframe_sql)
        except Exception:
            pass

    if not frames:
        app.output(
            CommandResult(
                process_name=process_name,
                trace_path=app.trace,
                success=False,
                error=ErrorInfo(
                    "FRAME_DATA_UNAVAILABLE",
                    "Frame timeline data not available in this trace.",
                ),
                result={},
            ),
            frame_jank_render,
        )
        return

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result={
                "totalCount": len(frames),
                "frames": frames,
                "filters": {
                    "process_name": process_name,
                    "jank_threshold_ms": thresh,
                    "severity_filter": severity,
                },
            },
        ),
        frame_jank_render,
    )


@frame.command("summary")
@click.pass_context
def frame_summary(ctx: click.Context) -> None:
    """Frame performance summary"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")

    sql = f"""
        INCLUDE PERFETTO MODULE android.frames.per_frame_metrics;
        WITH frame_metrics AS (
          SELECT COUNT(*) AS total_frames,
                 SUM(CASE WHEN afs.was_jank THEN 1 ELSE 0 END) AS jank_frames,
                 SUM(CASE WHEN afs.was_slow_frame THEN 1 ELSE 0 END) AS slow_frames,
                 SUM(CASE WHEN afs.was_big_jank THEN 1 ELSE 0 END) AS big_jank_frames,
                 SUM(CASE WHEN afs.was_huge_jank THEN 1 ELSE 0 END) AS huge_jank_frames,
                 AVG(afs.cpu_time) / 1e6 AS avg_cpu_time_ms, MAX(afs.cpu_time) / 1e6 AS max_cpu_time_ms,
                 PERCENTILE(afs.cpu_time, 0.95) / 1e6 AS p95_cpu_time_ms, PERCENTILE(afs.cpu_time, 0.99) / 1e6 AS p99_cpu_time_ms
          FROM android_frame_stats afs JOIN android_frames af USING(frame_id)
          WHERE af.process_name = '{safe_proc}'
        )
        SELECT total_frames, jank_frames,
               CAST(CASE WHEN total_frames > 0 THEN 100.0 * jank_frames / total_frames ELSE 0 END AS REAL) AS jank_rate_percent,
               slow_frames, big_jank_frames, huge_jank_frames,
               CAST(avg_cpu_time_ms AS REAL) AS avg_cpu_time_ms, CAST(max_cpu_time_ms AS REAL) AS max_cpu_time_ms,
               CAST(p95_cpu_time_ms AS REAL) AS p95_cpu_time_ms, CAST(p99_cpu_time_ms AS REAL) AS p99_cpu_time_ms,
               CASE WHEN (CASE WHEN total_frames > 0 THEN 100.0 * jank_frames / total_frames ELSE 0 END) < 1 THEN 'EXCELLENT'
                    WHEN (CASE WHEN total_frames > 0 THEN 100.0 * jank_frames / total_frames ELSE 0 END) < 5 THEN 'GOOD'
                    WHEN (CASE WHEN total_frames > 0 THEN 100.0 * jank_frames / total_frames ELSE 0 END) < 10 THEN 'ACCEPTABLE'
                    ELSE 'POOR' END AS performance_rating
        FROM frame_metrics;
    """

    def _has_data(rows: list[dict]) -> bool:
        return bool(rows) and (rows[0].get("total_frames") or 0) > 0

    summary = None
    try:
        rows = tp.query(sql)
        if _has_data(rows):
            summary = rows[0]
    except Exception:
        pass

    if summary is None:
        fallback_sql = f"""
            WITH doframes AS (
              SELECT s.dur
              FROM slice s
              JOIN thread_track tt ON s.track_id = tt.id
              JOIN thread t ON tt.utid = t.utid
              JOIN process p ON t.upid = p.upid
              WHERE p.name GLOB '{safe_proc}'
                AND t.is_main_thread = 1
                AND s.name GLOB 'Choreographer#doFrame*'
            )
            SELECT
              COUNT(*) AS total_frames,
              SUM(CASE WHEN dur > 16.6e6 THEN 1 ELSE 0 END) AS jank_frames,
              SUM(CASE WHEN dur > 50e6 THEN 1 ELSE 0 END) AS big_jank_frames,
              SUM(CASE WHEN dur > 200e6 THEN 1 ELSE 0 END) AS huge_jank_frames,
              CAST(CASE WHEN COUNT(*) > 0 THEN 100.0 * SUM(CASE WHEN dur > 16.6e6 THEN 1 ELSE 0 END) / COUNT(*) ELSE 0 END AS REAL) AS jank_rate_percent,
              CAST(AVG(dur) / 1e6 AS REAL) AS avg_cpu_time_ms,
              CAST(MAX(dur) / 1e6 AS REAL) AS max_cpu_time_ms
            FROM doframes;
        """
        try:
            rows = tp.query(fallback_sql)
            if _has_data(rows):
                summary = rows[0]
                summary["slow_frames"] = None
                jank_rate = summary.get("jank_rate_percent") or 0
                summary["performance_rating"] = (
                    "EXCELLENT"
                    if jank_rate < 1
                    else "GOOD"
                    if jank_rate < 5
                    else "ACCEPTABLE"
                    if jank_rate < 10
                    else "POOR"
                )
        except Exception:
            pass

    if summary is None:
        summary = {
            "total_frames": 0,
            "jank_frames": None,
            "jank_rate_percent": 0,
            "slow_frames": None,
            "big_jank_frames": None,
            "huge_jank_frames": None,
            "performance_rating": "UNKNOWN",
        }

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result=summary,
        ),
        frame_summary_render,
    )
