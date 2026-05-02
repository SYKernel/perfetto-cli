---
name: perfetto-cli-usage
description: >
  Guide for using perfetto-cli to analyze Android Perfetto trace files. Use this skill whenever the user
  asks about Android performance analysis, trace analysis, ANR detection, frame jank, CPU profiling,
  memory leak detection, binder transactions, or mentions perfetto/trace files. Also trigger when the user
  provides a .perfetto-trace file, asks to diagnose app slowness/freezes/crashes, or needs help with
  any perfetto-cli command. Even if the user just says "analyze this trace" or "why is my app slow",
  this skill applies.
---

# perfetto-cli — Android Trace 分析工具

perfetto-cli 是一个基于 Perfetto 的命令行性能分析工具，支持 ANR 检测、帧卡顿分析、CPU/内存/Binder 分析，以及任意 PerfettoSQL 查询。

## 安装

```bash
pip install perfetto-cli
# 或免安装运行
uvx perfetto-cli --help
```

## 命令格式

```
perfetto-cli [全局选项] <命令组> <子命令> [命令选项]
```

### 全局选项

| 选项 | 说明 | 必填 |
|------|------|------|
| `-t, --trace <path>` | trace 文件路径 | 分析命令必填，trace 命令不需要 |
| `-p, --process <name>` | 进程名过滤 | 大部分分析命令必填 |
| `-f, --format <type>` | 输出格式：`json` / `table` / `text` | 默认 `text` |
| `-v, --verbose` | 详细输出 | 否 |
| `--tp-path <path>` | 自定义 trace_processor 路径 | 否 |

## 分析工作流

当用户提供 trace 文件并描述性能问题时，按以下思路选择命令：

### 问题 → 命令映射

| 用户描述的问题 | 推荐命令 | 理由 |
|----------------|----------|------|
| 应用卡死/无响应/ANR | `anr detect` → `anr root-cause` | 先检测 ANR 事件，再做根因分析 |
| 界面卡顿/掉帧/不流畅 | `frame jank` → `frame summary` | 先定位卡顿帧，再看整体评级 |
| 应用慢/耗电/CPU 占用高 | `cpu utilization` → `cpu hotspots` | 先看线程 CPU 占比，再定位热点函数 |
| 线程阻塞/锁竞争 | `cpu contention` | 直接看线程竞争 |
| 内存增长/OOM/泄漏 | `memory leak` → `memory heap` | 先检测泄漏趋势，再看堆内存分布 |
| Binder 调用慢/IPC 超时 | `binder profile` | 直接看 Binder 事务延迟 |
| 不确定/全面分析 | 依次执行多个命令 | 见下方"全面分析流程" |

### 分析前：确认进程存在

在执行任何分析命令之前，先确认目标进程在 trace 中存在且有足够的数据：

```bash
perfetto-cli -t <trace> query sql --query "SELECT p.name, p.pid, COUNT(s.id) as slice_count FROM process p LEFT JOIN thread t ON p.upid = t.upid LEFT JOIN slice s ON s.track_id IN (SELECT id FROM thread_track WHERE utid = t.utid) WHERE p.name IS NOT NULL AND p.name != '' GROUP BY p.name, p.pid ORDER BY slice_count DESC"
```

这一步能帮你了解 trace 中有哪些进程、各自有多少数据。如果用户指定的进程名不在列表中，提前告知并建议重新采集。

### 空结果处理

当分析命令（如 `frame jank`、`anr detect`）返回 0 条结果时，**不要直接认为进程不存在**。空结果有两种含义：

1. **进程确实不在 trace 中** — 用上面的 SQL 确认，如果进程不存在则建议重新采集
2. **进程存在但该维度无异常** — 进程有 slice 数据，只是该项检测没有命中（比如没有 jank 帧、没有 ANR 事件），这是正常的。继续分析其他维度。

区分方法：看 SQL 查询结果中该进程的 `slice_count`。如果 > 0，说明进程存在，空结果代表该维度正常。

遇到空结果时，也可以用 SQL 直接查询底层数据做补充分析：

```bash
# 查看进程的所有 Choreographer doFrame 帧（即使未被标记为 jank）
perfetto-cli -t <trace> query sql --query "SELECT s.name, s.dur/1000000.0 as dur_ms, s.ts/1000000.0 as ts_ms FROM slice s JOIN thread_track tt ON s.track_id = tt.id JOIN thread t ON tt.utid = t.utid JOIN process p ON t.upid = p.upid WHERE p.name LIKE '%<process>%' AND s.name LIKE 'Choreographer#doFrame%' ORDER BY s.dur DESC LIMIT 20"

# 查看进程的主线程 top 耗时 slice
perfetto-cli -t <trace> query sql --query "SELECT s.name, s.dur/1000000.0 as dur_ms FROM slice s JOIN thread_track tt ON s.track_id = tt.id JOIN thread t ON tt.utid = t.utid JOIN process p ON t.upid = p.upid WHERE p.name LIKE '%<process>%' AND t.is_main_thread = 1 ORDER BY s.dur DESC LIMIT 20"
```

### 全面分析流程

当用户没有明确方向时，按此顺序执行（哪一步发现问题就深入哪一步）：

0. **确认进程** — 用 SQL 查询确认目标进程存在并了解数据量
1. `frame summary` — 快速了解帧渲染质量
2. `frame jank` — 如果帧性能差，定位具体卡顿帧
3. `anr detect` — 检查是否有 ANR 事件
4. `cpu utilization` — 看各线程 CPU 开销
5. `cpu hotspots` — 定位主线程耗时函数
6. `memory leak` — 检测内存增长趋势
7. `binder profile` — 检查 Binder IPC 延迟

如果某一步返回空结果，不要停下来——继续执行后续步骤。如果内置命令无法获取足够信息，用 `query sql` 直接查询底层数据做补充。

## 命令参考

### ANR 分析

```bash
# 检测 ANR 事件
perfetto-cli -t <trace> -p <process> anr detect
perfetto-cli -t <trace> -p <process> anr detect --min-duration 3000
perfetto-cli -t <trace> -p <process> anr detect --time-range 0,10000

# ANR 根因分析（需指定 ANR 时间戳，从 detect 结果获取）
perfetto-cli -t <trace> -p <process> anr root-cause --anr-timestamp <ts>
perfetto-cli -t <trace> -p <process> anr root-cause --anr-timestamp <ts> --window 8000
```

### 帧性能分析

```bash
# 检测卡顿帧（严重性：SMOOTH / JANK / BIG_JANK / HUGE_JANK）
perfetto-cli -t <trace> -p <process> frame jank
perfetto-cli -t <trace> -p <process> frame jank --threshold 16
perfetto-cli -t <trace> -p <process> frame jank --severity BIG_JANK

# 帧性能概要（含评级）
perfetto-cli -t <trace> -p <process> frame summary
```

### CPU 分析

```bash
# 线程级 CPU 利用率
perfetto-cli -t <trace> -p <process> cpu utilization
perfetto-cli -t <trace> -p <process> cpu utilization --include-frequency
perfetto-cli -t <trace> -p <process> cpu utilization --group-by process

# 主线程热点 slice
perfetto-cli -t <trace> -p <process> cpu hotspots --limit 30
perfetto-cli -t <trace> -p <process> cpu hotspots --min-duration 5

# 线程竞争分析
perfetto-cli -t <trace> -p <process> cpu contention
perfetto-cli -t <trace> -p <process> cpu contention --min-block 50
```

### 内存分析

```bash
# 内存泄漏检测（基于 RSS 增长趋势）
perfetto-cli -t <trace> -p <process> memory leak
perfetto-cli -t <trace> -p <process> memory leak --growth-threshold 10
perfetto-cli -t <trace> -p <process> memory leak --duration 120000

# 堆内存 Dominator Tree
perfetto-cli -t <trace> -p <process> memory heap
perfetto-cli -t <trace> -p <process> memory heap --max-classes 50
```

### Binder 分析

```bash
# Binder 事务分析
perfetto-cli -t <trace> -p <process> binder profile
perfetto-cli -t <trace> -p <process> binder profile --min-latency 20
perfetto-cli -t <trace> -p <process> binder profile --group-by aidl
perfetto-cli -t <trace> -p <process> binder profile --group-by server_process
```

### SQL 查询

```bash
# 执行任意 PerfettoSQL
perfetto-cli -t <trace> query sql --query "SELECT * FROM slice LIMIT 10"
perfetto-cli -t <trace> query sql --file query.sql

# 搜索 slice
perfetto-cli -t <trace> query find-slices --pattern "Choreographer"
perfetto-cli -t <trace> query find-slices --pattern "doFrame" --match-mode exact --limit 50

# slice 详细信息
perfetto-cli -t <trace> query slice-info --name "Choreographer#doFrame"
```

### Trace 采集（通过 adb 从设备采集）

```bash
# 开始采集
perfetto-cli trace start
perfetto-cli trace start --duration 30s
perfetto-cli trace start --buffer-size 64mb
perfetto-cli trace start --config my-config.pbtx
perfetto-cli trace start -s <serial>  # 指定设备

# 停止采集
perfetto-cli trace stop
perfetto-cli trace stop -o ./traces

# 一键采集
perfetto-cli trace run --duration 15s -o ./traces
```

## 输出格式选择

- **text**（默认）：人类友好的彩色终端输出，适合交互式查看
- **table**：ASCII 表格，适合对齐查看大量数据
- **json**：机器可读，适合后续脚本处理或传给其他工具

当 AI 助手需要进一步处理分析结果时，使用 `-f json` 获取结构化数据。当只是展示给用户看时，使用默认的 `text` 格式即可。

## 注意事项

- 分析命令需要 `-t` 指定 trace 文件路径，trace 采集命令不需要
- 大部分分析命令需要 `-p` 指定进程名（query 和 trace 命令除外）
- trace 文件扩展名通常为 `.perfetto-trace`
- `anr root-cause` 需要先从 `anr detect` 获取 ANR 时间戳
- `trace start/stop/run` 命令需要设备通过 adb 连接
- 如果不确定进程名，可以先用 `query sql --query "SELECT DISTINCT name FROM process"` 查看所有进程
- **空结果 ≠ 进程不存在**：内置命令（如 `frame jank`）返回空结果时，可能只是该维度无异常。务必用 SQL 确认进程是否存在后再下结论，并用 `query sql` 做补充分析
