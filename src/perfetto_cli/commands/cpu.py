from __future__ import annotations


import click

from perfetto_cli.types import CommandResult, RenderConfig, TableColumn


def _cpu_util_text(result: dict) -> str:
    summary = result.get("summary") or {}
    threads = result.get("threads") or []
    lines = ["CPU Utilization"]
    if summary:
        lines.append(
            f"  Total Runtime: {(summary.get('runtimeSecondsTotal') or 0):.2f}s"
        )
        lines.append(f"  CPU of Trace:  {(summary.get('cpuPercentOfTrace') or 0):.1f}%")
        lines.append(f"  Threads:       {summary.get('threadsCount')}")
    for t in threads[:10]:
        main = " [main]" if t.get("isMainThread") else ""
        lines.append(
            f"  {t.get('threadName')}{main}: {(t.get('cpuPercent') or 0):.1f}% ({(t.get('runtimeSeconds') or 0):.3f}s)"
        )
    return "\n".join(lines)


cpu_util_render = RenderConfig(
    table_columns=[
        TableColumn("threadName", "Thread"),
        TableColumn("cpuPercent", "CPU %", "right"),
        TableColumn("runtimeSeconds", "Runtime (s)", "right"),
        TableColumn("scheduleCount", "Sched Count", "right"),
        TableColumn("avgSliceMs", "Avg Slice (ms)", "right"),
    ],
    text_renderer=_cpu_util_text,
)


def _cpu_hotspots_text(result: dict) -> str:
    hotspots = result.get("hotspots") or []
    if not hotspots:
        return "No main-thread hotspots found."
    summary = result.get("summary") or {}
    lines = [f"Main Thread Hotspots: {summary.get('totalCount', len(hotspots))}"]
    for h in hotspots[:15]:
        lines.append(
            f"  {(h.get('durMs') or 0):.1f}ms - {h.get('name')} [{h.get('category', 'N/A')}]"
        )
    return "\n".join(lines)


cpu_hotspots_render = RenderConfig(
    table_columns=[
        TableColumn("name", "Slice Name"),
        TableColumn("durMs", "Duration (ms)", "right"),
        TableColumn("category", "Category"),
        TableColumn("threadName", "Thread"),
    ],
    text_renderer=_cpu_hotspots_text,
)

cpu_contention_render = RenderConfig(
    table_columns=[
        TableColumn("severity", "Severity"),
        TableColumn("blocked_thread_name", "Blocked Thread"),
        TableColumn("blocking_thread_name", "Blocking Thread"),
        TableColumn("total_blocked_ms", "Total (ms)", "right"),
        TableColumn("contention_count", "Count", "right"),
    ],
)


def _classify_severity(
    is_main: bool, max_ms: float, avg_ms: float, total_ms: float
) -> str:
    if is_main and max_ms > 100:
        return "CRITICAL"
    if max_ms > 500 or total_ms > 1000:
        return "HIGH"
    if avg_ms > 50:
        return "MEDIUM"
    return "LOW"


@click.group("cpu")
def cpu() -> None:
    """CPU & Thread Analysis"""


@cpu.command("utilization")
@click.option("--group-by", default="thread", help="Group by: thread|process")
@click.option(
    "--include-frequency", is_flag=True, help="Include DVFS frequency analysis"
)
@click.pass_context
def cpu_utilization(ctx: click.Context, group_by: str, include_frequency: bool) -> None:
    """Per-thread CPU utilization"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")

    cpu_sql = f"""
        INCLUDE PERFETTO MODULE linux.cpu.utilization.process;
        SELECT t.name AS thread_name, t.is_main_thread AS is_main_thread,
               SUM(s.dur) AS total_runtime_ns, COUNT(DISTINCT s.cpu) AS cpus_used,
               COUNT(*) AS schedule_count, AVG(s.dur) AS avg_slice_duration_ns,
               MAX(s.dur) AS max_slice_duration_ns,
               CAST(SUM(s.dur) * 100.0 / trace_dur() AS REAL) AS cpu_percent
        FROM sched_slice s JOIN thread t USING(utid) JOIN process p USING(upid)
        WHERE p.name GLOB '{safe_proc}'
        GROUP BY t.utid ORDER BY total_runtime_ns DESC;
    """

    rows = tp.query(cpu_sql)
    total_runtime_ns = 0
    threads = []
    for r in rows:
        rt = r.get("total_runtime_ns") or 0
        total_runtime_ns += rt
        threads.append(
            {
                "threadName": r.get("thread_name"),
                "isMainThread": bool(r.get("is_main_thread")),
                "runtimeSeconds": rt / 1e9,
                "cpuPercent": r.get("cpu_percent") or 0,
                "cpusUsed": r.get("cpus_used"),
                "scheduleCount": r.get("schedule_count"),
                "avgSliceMs": (r.get("avg_slice_duration_ns") or 0) / 1e6,
                "maxSliceMs": (r.get("max_slice_duration_ns") or 0) / 1e6,
            }
        )

    frequency = None
    if include_frequency:
        try:
            dvfs_sql = """
                INCLUDE PERFETTO MODULE android.dvfs;
                SELECT cpu, AVG(value) AS avg_khz, MIN(value) AS min_khz, MAX(value) AS max_khz
                FROM android_dvfs_counters WHERE name LIKE 'cpufreq%'
                GROUP BY cpu ORDER BY cpu;
            """
            per_cpu = tp.query(dvfs_sql)
            if per_cpu:
                avg_all = sum(r.get("avg_khz") or 0 for r in per_cpu) / len(per_cpu)
                frequency = {
                    "avgCpuFreqKHz": avg_all,
                    "perCpu": [
                        {
                            "cpu": r.get("cpu"),
                            "avgKHz": r.get("avg_khz"),
                            "minKHz": r.get("min_khz"),
                            "maxKHz": r.get("max_khz"),
                        }
                        for r in per_cpu
                    ],
                }
        except Exception:
            try:
                fb_sql = """
                    SELECT ct.cpu AS cpu, AVG(c.value) AS avg_khz, MIN(c.value) AS min_khz, MAX(c.value) AS max_khz
                    FROM counter c JOIN cpu_counter_track ct ON c.track_id = ct.id
                    WHERE ct.name = 'cpufreq' GROUP BY ct.cpu ORDER BY ct.cpu;
                """
                per_cpu = tp.query(fb_sql)
                if per_cpu:
                    avg_all = sum(r.get("avg_khz") or 0 for r in per_cpu) / len(per_cpu)
                    frequency = {
                        "avgCpuFreqKHz": avg_all,
                        "perCpu": [
                            {
                                "cpu": r.get("cpu"),
                                "avgKHz": r.get("avg_khz"),
                                "minKHz": r.get("min_khz"),
                                "maxKHz": r.get("max_khz"),
                            }
                            for r in per_cpu
                        ],
                    }
            except Exception:
                pass

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result={
                "processName": process_name,
                "groupBy": group_by,
                "summary": {
                    "runtimeSecondsTotal": total_runtime_ns / 1e9,
                    "cpuPercentOfTrace": sum(t["cpuPercent"] for t in threads),
                    "threadsCount": len(threads),
                },
                "threads": threads,
                "frequency": frequency,
            },
        ),
        cpu_util_render,
    )


@cpu.command("hotspots")
@click.option("--limit", default="20", help="Max results")
@click.option("--time-range", default=None, help="Time range (ms)")
@click.option("--min-duration", default=None, help="Min duration filter (ms)")
@click.pass_context
def cpu_hotspots(
    ctx: click.Context, limit: str, time_range: str | None, min_duration: str | None
) -> None:
    """Main thread top-N hotspot slices"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)

    safe_proc = process_name.replace("'", "''")
    if "*" not in safe_proc:
        safe_proc = f"*{safe_proc}*"
    lim = min(500, max(1, int(limit) if limit.isdigit() else 20))

    where = [f"p.name GLOB '{safe_proc}'", "th.is_main_thread = 1"]
    if time_range:
        parts = time_range.split(",")
        s, e = float(parts[0]) * 1e6, float(parts[1]) * 1e6
        where.append(f"s.ts BETWEEN {s} AND {e}")
    if min_duration:
        where.append(f"s.dur >= {float(min_duration) * 1e6}")

    sql = f"""
        SELECT s.id AS slice_id, s.name AS slice_name, s.category, s.depth, s.track_id, tr.name AS track_name,
               CAST(s.ts / 1e6 AS INT) AS ts_ms, CAST((s.ts + s.dur) / 1e6 AS INT) AS end_ts_ms,
               CAST(s.dur / 1e6 AS REAL) AS dur_ms, th.name AS thread_name, th.tid, th.is_main_thread, p.name AS process_name, p.pid
        FROM slice s JOIN thread_track ttr ON s.track_id = ttr.id JOIN thread th ON ttr.utid = th.utid
        JOIN process p ON th.upid = p.upid LEFT JOIN track tr ON s.track_id = tr.id
        WHERE {" AND ".join(where)} ORDER BY s.dur DESC LIMIT {lim};
    """

    rows = tp.query(sql)
    hotspots = [
        {
            "sliceId": r.get("slice_id"),
            "name": r.get("slice_name"),
            "category": r.get("category"),
            "depth": r.get("depth"),
            "tsMs": r.get("ts_ms"),
            "endTsMs": r.get("end_ts_ms"),
            "durMs": r.get("dur_ms"),
            "threadName": r.get("thread_name"),
            "tid": r.get("tid"),
            "isMainThread": bool(r.get("is_main_thread")),
            "processName": r.get("process_name"),
            "pid": r.get("pid"),
        }
        for r in rows
    ]

    max_dur = max((h.get("durMs") or 0 for h in hotspots), default=0)
    avg_dur = (
        sum(h.get("durMs") or 0 for h in hotspots) / len(hotspots) if hotspots else 0
    )

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result={
                "filters": {
                    "processName": process_name,
                    "limit": lim,
                    "minDurationMs": float(min_duration) if min_duration else None,
                },
                "hotspots": hotspots,
                "summary": {
                    "totalCount": len(hotspots),
                    "maxDurMs": max_dur,
                    "avgDurMs": avg_dur,
                },
            },
        ),
        cpu_hotspots_render,
    )


@cpu.command("contention")
@click.option("--time-range", default=None, help="Time range (ms)")
@click.option("--min-block", default="50", help="Minimum block duration (ms)")
@click.pass_context
def cpu_contention(ctx: click.Context, time_range: str | None, min_block: str) -> None:
    """Thread contention analysis"""
    from perfetto_cli.cli import require_trace, require_process, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = require_process(app)
    safe_proc = process_name.replace("'", "''")
    min_block_ns = float(min_block) * 1e6

    where = [f"upid = (SELECT upid FROM process WHERE name = '{safe_proc}')"]
    if time_range:
        parts = time_range.split(",")
        s, e = float(parts[0]) * 1e6, float(parts[1]) * 1e6
        where.append(f"(ts + dur >= {s} AND ts <= {e})")
    if min_block_ns > 0:
        where.append(f"dur >= {min_block_ns}")

    primary_sql = f"""
        INCLUDE PERFETTO MODULE android.monitor_contention;
        WITH events AS (SELECT * FROM android_monitor_contention WHERE {" AND ".join(where)}),
        agg AS (
          SELECT blocked_thread_name, blocking_thread_name, short_blocking_method_name,
                 COUNT(*) as contention_count, SUM(dur)/1e6 as total_blocked_ms,
                 AVG(dur)/1e6 as avg_blocked_ms, MAX(dur)/1e6 as max_blocked_ms,
                 SUM(waiter_count) as total_waiters, MAX(blocked_thread_waiter_count) as max_concurrent_waiters
          FROM events GROUP BY blocked_thread_name, blocking_thread_name, short_blocking_method_name
        )
        SELECT blocked_thread_name, blocking_thread_name, short_blocking_method_name,
               contention_count, CAST(total_blocked_ms AS REAL) as total_blocked_ms,
               CAST(avg_blocked_ms AS REAL) as avg_blocked_ms, CAST(max_blocked_ms AS REAL) as max_blocked_ms,
               total_waiters, max_concurrent_waiters
        FROM agg ORDER BY total_blocked_ms DESC LIMIT 80;
    """

    source = "monitor_contention"
    try:
        rows = tp.query(primary_sql)
        contentions = []
        for r in rows:
            is_main = "main" in (r.get("blocked_thread_name") or "").lower()
            contentions.append(
                {
                    **r,
                    "blocked_is_main_thread": is_main,
                    "severity": _classify_severity(
                        is_main,
                        r.get("max_blocked_ms") or 0,
                        r.get("avg_blocked_ms") or 0,
                        r.get("total_blocked_ms") or 0,
                    ),
                }
            )
    except Exception as e:
        msg = str(e)
        if (
            "android_monitor_contention" in msg
            or "android.monitor_contention" in msg
            or "no such" in msg.lower()
        ):
            source = "scheduler_inferred"
            time_filter = ""
            if time_range:
                parts = time_range.split(",")
                s2, e2 = float(parts[0]) * 1e6, float(parts[1]) * 1e6
                time_filter = f"AND ts.ts + ts.dur >= {s2} AND ts.ts <= {e2}"
            dur_filter = f"AND ts.dur >= {min_block_ns}" if min_block_ns > 0 else ""

            fb_sql = f"""
                WITH target AS (SELECT upid FROM process WHERE name = '{safe_proc}')
                SELECT bt.name AS blocked_thread_name, bt.is_main_thread AS blocked_is_main_thread,
                       wt.name AS waker_thread_name, SUM(ts.dur)/1e6 AS total_blocked_ms,
                       AVG(ts.dur)/1e6 AS avg_blocked_ms, MAX(ts.dur)/1e6 AS max_blocked_ms,
                       COUNT(*) AS blocked_events
                FROM thread_state ts JOIN thread bt ON bt.utid = ts.utid JOIN process p USING(upid)
                LEFT JOIN thread wt ON wt.utid = ts.waker_utid
                WHERE p.upid = (SELECT upid FROM target) AND ts.state IN ('S','D') {dur_filter} {time_filter}
                GROUP BY blocked_thread_name, blocked_is_main_thread, waker_thread_name
                ORDER BY total_blocked_ms DESC LIMIT 80;
            """
            rows = tp.query(fb_sql)
            contentions = []
            for r in rows:
                is_main = bool(r.get("blocked_is_main_thread"))
                contentions.append(
                    {
                        "blocked_thread_name": r.get("blocked_thread_name"),
                        "blocking_thread_name": r.get("waker_thread_name"),
                        "short_blocking_method_name": None,
                        "contention_count": r.get("blocked_events"),
                        "total_blocked_ms": r.get("total_blocked_ms"),
                        "avg_blocked_ms": r.get("avg_blocked_ms"),
                        "max_blocked_ms": r.get("max_blocked_ms"),
                        "total_waiters": None,
                        "max_concurrent_waiters": None,
                        "blocked_is_main_thread": is_main,
                        "severity": _classify_severity(
                            is_main,
                            r.get("max_blocked_ms") or 0,
                            r.get("avg_blocked_ms") or 0,
                            r.get("total_blocked_ms") or 0,
                        ),
                    }
                )
        else:
            raise

    app.output(
        CommandResult(
            process_name=process_name,
            trace_path=app.trace,
            success=True,
            result={
                "totalCount": len(contentions),
                "contentions": contentions,
                "filters": {"process_name": process_name},
                "analysisSource": source,
            },
        ),
        cpu_contention_render,
    )
