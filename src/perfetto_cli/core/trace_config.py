from __future__ import annotations

from pathlib import Path

DEFAULT_CONFIG = """\
buffers {
  size_kb: 32768
  fill_policy: RING_BUFFER
}

data_sources {
  config {
    name: "linux.ftrace"
    ftrace_config {
      ftrace_events: "sched/sched_switch"
      ftrace_events: "sched/sched_wakeup"
      ftrace_events: "sched/sched_wakeup_new"
      ftrace_events: "sched/sched_process_exit"
      ftrace_events: "sched/sched_process_free"
      ftrace_events: "power/cpu_frequency"
      ftrace_events: "power/cpu_idle"
      ftrace_events: "power/suspend_resume"
      ftrace_events: "task/task_newtask"
      ftrace_events: "task/task_rename"
      ftrace_events: "vmscan/*"
      ftrace_events: "oom/oom_score_adj_update"
      ftrace_events: "lowmemorykiller/*"
      ftrace_events: "binder/*"
      ftrace_events: "fence/*"
      ftrace_events: "gpu_mem/gpu_mem_total"
      atrace_categories: "gfx"
      atrace_categories: "input"
      atrace_categories: "view"
      atrace_categories: "wm"
      atrace_categories: "am"
      atrace_categories: "sm"
      atrace_categories: "pm"
      atrace_categories: "ss"
      atrace_categories: "dalvik"
      atrace_categories: "bionic"
      atrace_categories: "binder_driver"
      atrace_categories: "sched"
      atrace_categories: "freq"
      atrace_categories: "idle"
      atrace_categories: "disk"
      atrace_categories: "memory"
      atrace_apps: "*"
    }
  }
}

data_sources {
  config {
    name: "linux.process_stats"
    process_stats_config {
      scan_all_processes_on_start: true
      proc_stats_poll_ms: 1000
    }
  }
}

data_sources {
  config {
    name: "linux.sys_stats"
    sys_stats_config {
      meminfo_period_ms: 1000
      meminfo_counters: MEMINFO_MEM_TOTAL
      meminfo_counters: MEMINFO_MEM_FREE
      meminfo_counters: MEMINFO_MEM_AVAILABLE
      meminfo_counters: MEMINFO_CACHED
      meminfo_counters: MEMINFO_SWAP_CACHED
      vmstat_period_ms: 1000
      vmstat_counters: VMSTAT_NR_FREE_PAGES
      vmstat_counters: VMSTAT_PGFAULT
      vmstat_counters: VMSTAT_PGMAJFAULT
      stat_period_ms: 1000
    }
  }
}

duration_ms: 10000
"""


def load_trace_config(
    config_path: str | None = None,
    duration: str | None = None,
    buffer_size: str | None = None,
) -> str:
    if config_path:
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")
        return path.read_text()

    config = DEFAULT_CONFIG

    if duration:
        duration_ms = _parse_duration(duration)
        config = _replace_field(config, "duration_ms", str(duration_ms))

    if buffer_size:
        size_kb = _parse_buffer_size(buffer_size)
        config = _replace_field(config, "size_kb", str(size_kb))

    return config


def _parse_duration(value: str) -> int:
    value = value.strip().lower()
    if value.endswith("ms"):
        return int(value[:-2])
    if value.endswith("s"):
        return int(float(value[:-1]) * 1000)
    if value.endswith("m"):
        return int(float(value[:-1]) * 60 * 1000)
    return int(value)


def _parse_buffer_size(value: str) -> int:
    value = value.strip().lower()
    if value.endswith("kb"):
        return int(value[:-2])
    if value.endswith("mb"):
        return int(float(value[:-2]) * 1024)
    if value.endswith("gb"):
        return int(float(value[:-2]) * 1024 * 1024)
    return int(value)


def _replace_field(config: str, field: str, new_value: str) -> str:
    lines = config.splitlines()
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(f"{field}:"):
            indent = line[: len(line) - len(line.lstrip())]
            result.append(f"{indent}{field}: {new_value}")
        else:
            result.append(line)
    return "\n".join(result)
