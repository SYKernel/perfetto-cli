from __future__ import annotations

import math

import click

from perfetto_cli.types import CommandResult, ErrorInfo, RenderConfig, TableColumn


def _analyze_severity(anr: dict) -> str:
    severity = "MEDIUM"
    main_state = anr.get("main_thread_state")
    if main_state in ("D", "S"):
        severity = "HIGH"
    gc_events = anr.get("gc_events_near_anr") or 0
    if gc_events > 10:
        severity = "CRITICAL"
    elif gc_events > 5 and severity == "MEDIUM":
        severity = "HIGH"
    proc_name = anr.get("process_name") or ""
    critical_procs = ["system_server", "com.android.systemui", "com.android.launcher"]
    if any(c in proc_name for c in critical_procs) and severity in ("MEDIUM", "LOW"):
        severity = "HIGH"
    return severity


def _anr_detect_text(result: dict) -> str:
    anrs = result.get("anrs") or []
    if not anrs:
        return "No ANR events detected."
    lines = [f"ANR Events Detected: {len(anrs)}"]
    for a in anrs:
        lines.append(
            f"  [{a.get('severity')}] {a.get('process_name')} @ {a.get('timestampMs')}ms - {a.get('subject', 'N/A')}"
        )
    return "\n".join(lines)


anr_detect_render = RenderConfig(
    table_columns=[
        TableColumn("severity", "Severity"),
        TableColumn("process_name", "Process"),
        TableColumn("timestampMs", "Time (ms)", "right"),
        TableColumn("main_thread_state", "Main Thread"),
        TableColumn("gc_events_near_anr", "GC Events", "right"),
        TableColumn("subject", "Subject"),
    ],
    text_renderer=_anr_detect_text,
)


def _anr_root_cause_text(result: dict) -> str:
    insights = result.get("insights") or {}
    causes = insights.get("likelyCauses") or []
    rationale = insights.get("rationale") or []
    lines = ["ANR Root Cause Analysis"]
    if not causes:
        lines.append("  No specific root cause identified.")
    else:
        lines.append(f"  Likely causes: {', '.join(causes)}")
        for r in rationale:
            lines.append(f"  - {r}")
    notes = result.get("notes") or []
    if notes:
        lines.append("  Notes:")
        for n in notes:
            lines.append(f"    {n}")
    return "\n".join(lines)


anr_root_cause_render = RenderConfig(text_renderer=_anr_root_cause_text)


@click.group("anr")
def anr() -> None:
    """ANR Analysis"""


@anr.command("detect")
@click.option("--min-duration", default="0", help="Minimum ANR duration filter (ms)")
@click.option(
    "--time-range", default=None, help="Time range filter (ns), format: start,end"
)
@click.pass_context
def anr_detect(ctx: click.Context, min_duration: str, time_range: str | None) -> None:
    """Detect ANR events in trace"""
    from perfetto_cli.cli import require_trace, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = app.process

    time_filter = ""
    if time_range:
        parts = time_range.split(",")
        s, e = float(parts[0]), float(parts[1])
        time_filter = f"AND ts >= {s} * 1e6 AND ts <= {e} * 1e6"

    proc_filter = (
        f"AND process_name GLOB '{(process_name or '').replace(chr(39), chr(39) * 2)}'"
        if process_name
        else ""
    )

    sql = f"""
        INCLUDE PERFETTO MODULE android.anrs;
        SELECT
          process_name, pid, upid, error_id, ts, subject,
          (SELECT state FROM thread_state ts2
           JOIN thread t USING(utid)
           WHERE t.upid = android_anrs.upid
             AND t.is_main_thread = 1
             AND ts2.ts <= android_anrs.ts
           ORDER BY ts2.ts DESC LIMIT 1) as main_thread_state,
          (SELECT COUNT(*) FROM slice s
           WHERE s.name LIKE '%GC%'
             AND s.ts BETWEEN android_anrs.ts - 5e9 AND android_anrs.ts) as gc_events_near_anr
        FROM android_anrs
        WHERE 1=1 {proc_filter} {time_filter}
        ORDER BY ts;
    """

    try:
        app.log("Executing ANR detect SQL")
        rows = tp.query(sql)
        anrs = []
        for row in rows:
            ts = row.get("ts")
            anr_entry = {
                **row,
                "timestampMs": math.floor(ts / 1e6) if ts is not None else None,
            }
            anr_entry["severity"] = _analyze_severity(anr_entry)
            anrs.append(anr_entry)

        result = CommandResult(
            process_name=process_name or "not-specified",
            trace_path=app.trace,
            success=True,
            result={
                "totalCount": len(anrs),
                "anrs": anrs,
                "filters": {
                    "process_name": process_name,
                    "min_duration_ms": int(min_duration),
                    "time_range": time_range,
                },
            },
        )
        app.output(result, anr_detect_render)
    except Exception as err:
        msg = str(err)
        if "android.anrs" in msg or "no such table" in msg.lower():
            result = CommandResult(
                process_name=process_name or "not-specified",
                trace_path=app.trace,
                success=False,
                error=ErrorInfo(
                    "ANR_DATA_UNAVAILABLE", "This trace does not contain ANR data."
                ),
                result={},
            )
            app.output(result, anr_detect_render)
        else:
            raise


@anr.command("root-cause")
@click.option("--anr-timestamp", required=True, help="ANR timestamp in milliseconds")
@click.option("--window", default="5000", help="Analysis window size (ms)")
@click.pass_context
def anr_root_cause(ctx: click.Context, anr_timestamp: str, window: str) -> None:
    """Analyze ANR root causes"""
    from perfetto_cli.cli import require_trace, AppContext

    app: AppContext = ctx.find_object(AppContext)  # type: ignore[assignment]
    tp = require_trace(app)
    process_name = app.process

    anchor_ms = float(anr_timestamp)
    half_ms = float(window)
    start_ms = max(0, anchor_ms - half_ms)
    end_ms = anchor_ms + half_ms
    start_ns = math.floor(start_ms * 1e6)
    end_ns = math.floor(end_ms * 1e6)

    safe_proc = (process_name or "").replace("'", "''")
    proc_filter = f"AND p.name GLOB '{safe_proc}'" if process_name else ""
    notes: list[str] = []

    # Main thread blocks
    main_thread_blocks: list[dict] = []
    try:
        sql = f"""
            SELECT ts.ts AS ts, ts.dur AS dur, ts.state AS state, ts.io_wait AS io_wait,
                   ts.waker_utid, wt.name AS waker_thread_name, wp.name AS waker_process_name
            FROM thread_state ts
            JOIN thread t USING(utid) JOIN process p USING(upid)
            LEFT JOIN thread wt ON ts.waker_utid = wt.utid
            LEFT JOIN process wp ON wt.upid = wp.upid
            WHERE t.is_main_thread = 1 {proc_filter}
              AND ts.ts BETWEEN {start_ns} AND {end_ns} AND ts.state != 'Running'
            ORDER BY ts.dur DESC LIMIT 20;
        """
        for r in tp.query(sql):
            main_thread_blocks.append(
                {
                    "tsMs": math.floor((r.get("ts") or 0) / 1e6),
                    "durMs": (r.get("dur") or 0) / 1e6,
                    "state": r.get("state"),
                    "ioWait": r.get("io_wait"),
                    "wakerThreadName": r.get("waker_thread_name"),
                    "wakerProcessName": r.get("waker_process_name"),
                }
            )
    except Exception as e:
        notes.append(f"mainThreadBlocks unavailable: {e}")

    # Binder delays
    binder_delays: list[dict] = []
    proc_filter2 = f"AND client_process GLOB '{safe_proc}'" if process_name else ""
    try:
        sql = f"""
            INCLUDE PERFETTO MODULE android.binder;
            SELECT binder_txn_id, client_ts AS ts, client_dur AS dur, server_process, aidl_name, method_name, is_main_thread
            FROM android_binder_txns
            WHERE 1=1 {proc_filter2} AND client_ts BETWEEN {start_ns} AND {end_ns} AND client_dur > 100e6
            ORDER BY client_dur DESC LIMIT 30;
        """
        for r in tp.query(sql):
            binder_delays.append(
                {
                    "binderTxnId": r.get("binder_txn_id"),
                    "clientTsMs": math.floor((r.get("ts") or 0) / 1e6),
                    "clientDurMs": (r.get("dur") or 0) / 1e6,
                    "serverProcess": r.get("server_process"),
                    "aidlName": r.get("aidl_name"),
                    "methodName": r.get("method_name"),
                    "clientMainThread": r.get("is_main_thread"),
                }
            )
    except Exception as e:
        msg = str(e)
        if (
            "android_binder_txns" in msg
            or "android.binder" in msg
            or "no such" in msg.lower()
        ):
            notes.append("binderDelays unavailable (module not present in trace)")
        else:
            notes.append(f"binderDelays error: {e}")

    # Memory pressure
    def query_mem(ts_ns_bound: int) -> dict | None:
        try:
            sql = f"""
                SELECT c.ts AS ts, c.value / 1024.0 / 1024.0 AS available_memory_mb
                FROM counter c JOIN counter_track ct ON c.track_id = ct.id
                WHERE (ct.name LIKE '%MemAvailable%' OR ct.name LIKE 'Mem.available%') AND c.ts <= {ts_ns_bound}
                ORDER BY c.ts DESC LIMIT 1;
            """
            rows = tp.query(sql)
            if not rows:
                notes.append("memoryPressure: no MemAvailable samples")
                return None
            return {
                "tsMs": math.floor((rows[0].get("ts") or 0) / 1e6),
                "availableMemoryMb": rows[0].get("available_memory_mb"),
            }
        except Exception as e:
            notes.append(f"memoryPressure unavailable: {e}")
            return None

    mem_start = query_mem(start_ns)
    mem_end = query_mem(end_ns)
    start_mb = mem_start.get("availableMemoryMb") if mem_start else None
    end_mb = mem_end.get("availableMemoryMb") if mem_end else None
    delta_mb = (
        (end_mb - start_mb) if start_mb is not None and end_mb is not None else None
    )

    # Lock contention
    lock_contention: list[dict] = []
    if process_name:
        try:
            sql = f"""
                INCLUDE PERFETTO MODULE android.monitor_contention;
                SELECT blocked_thread_name, blocking_thread_name, blocked_method_name,
                       short_blocking_method_name, blocking_src, waiter_count,
                       blocked_thread_waiter_count, dur, ts
                FROM android_monitor_contention
                WHERE upid = (SELECT upid FROM process WHERE name GLOB '{safe_proc}' LIMIT 1)
                  AND ts BETWEEN {start_ns} AND {end_ns} AND is_blocked_thread_main = 1
                ORDER BY dur DESC LIMIT 20;
            """
            for r in tp.query(sql):
                lock_contention.append(
                    {
                        "blockedThreadName": r.get("blocked_thread_name"),
                        "blockingThreadName": r.get("blocking_thread_name"),
                        "blockedMethod": r.get("blocked_method_name"),
                        "shortBlockingMethod": r.get("short_blocking_method_name"),
                        "durMs": (r.get("dur") or 0) / 1e6,
                        "tsMs": math.floor((r.get("ts") or 0) / 1e6),
                    }
                )
        except Exception as e:
            msg = str(e)
            if "android_monitor_contention" in msg or "no such" in msg.lower():
                notes.append("lockContention unavailable (module not present)")
            else:
                notes.append(f"lockContention error: {e}")
    else:
        notes.append("lockContention skipped (no process_name)")

    # Build insights
    likely: list[str] = []
    rationale: list[str] = []
    if binder_delays:
        long_binders = [b for b in binder_delays if (b.get("clientDurMs") or 0) >= 500]
        if long_binders:
            likely.append("binder_delay")
            rationale.append(f"{len(long_binders)} slow binder txn(s) >= 500ms")
    if main_thread_blocks:
        io_blocks = [
            m
            for m in main_thread_blocks
            if m.get("ioWait") == 1 or m.get("state") == "D"
        ]
        long_blocks = [m for m in main_thread_blocks if (m.get("durMs") or 0) >= 500]
        if io_blocks and long_blocks:
            likely.append("io_wait")
            rationale.append(
                f"Main thread IO/sleep with long block, count={len(long_blocks)}"
            )
    if lock_contention:
        long_locks = [lk for lk in lock_contention if (lk.get("durMs") or 0) >= 300]
        if long_locks:
            likely.append("lock_contention")
            rationale.append(
                f"Java monitor contention on main thread, count={len(long_locks)}"
            )
    if end_mb is not None and end_mb < 200:
        likely.append("memory_pressure")
        rationale.append(f"Low MemAvailable at window end (~{math.floor(end_mb)} MB)")
    if delta_mb is not None and delta_mb <= -200:
        likely.append("memory_pressure")
        rationale.append(f"MemAvailable dropped by {math.floor(delta_mb)} MB")

    result = CommandResult(
        process_name=process_name or "not-specified",
        trace_path=app.trace,
        success=True,
        result={
            "window": {"startMs": start_ms, "endMs": end_ms},
            "filters": {"process_name": process_name},
            "mainThreadBlocks": main_thread_blocks,
            "binderDelays": binder_delays,
            "memoryPressure": {"start": mem_start, "end": mem_end, "deltaMb": delta_mb},
            "lockContention": lock_contention,
            "insights": {
                "likelyCauses": likely,
                "rationale": rationale,
                "signalsUsed": [
                    "mainThreadBlocks",
                    "binderDelays",
                    "lockContention",
                    "memoryPressure",
                ],
            },
            "notes": notes,
        },
    )
    app.output(result, anr_root_cause_render)
