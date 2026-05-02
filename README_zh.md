# perfetto-cli

> Perfetto 性能追踪分析命令行工具 — ANR 检测、帧卡顿分析、CPU 利用率、内存泄漏检测、Binder 事务分析，以及任意 PerfettoSQL 查询，全部在终端完成。

[![CI](https://github.com/SYKernel/perfetto-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/SYKernel/perfetto-cli/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/perfetto-cli)](https://pypi.org/project/perfetto-cli/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

[English](README.md) | 中文 | [文档站点](https://sykernel.github.io/perfetto-cli/zh/)

---

## 安装

```bash
pip install perfetto-cli
```

或通过 uvx 免安装直接运行：

```bash
uvx perfetto-cli --help
```

### AI 工具集成（可选）

perfetto-cli 提供 skills 系统，可与 AI 编程助手（Claude Code、Cursor、Codex、Gemini CLI、OpenCode）集成。安装后，AI 工具能自动理解并使用 perfetto-cli 进行 trace 分析。

```bash
# 交互式安装 — 自动检测 AI 工具并引导完成配置
perfetto-cli skills install

# 或一键安装所有 skills 到所有检测到的工具
perfetto-cli skills install --all --target all --scope global
```

安装完成后，你可以自然地与 AI 助手对话：

```
> 我的应用感觉很卡，帮我分析这个 trace：./app-trace.perfetto-trace
```

AI 会自动运行相应的 perfetto-cli 命令并解读结果。详见 [AI 辅助使用](https://sykernel.github.io/perfetto-cli/zh/guide/ai-usage/)。

## 快速开始

```bash
# 检测 ANR 事件
perfetto-cli -t trace.perfetto-trace -p com.example.app anr detect

# 检测帧卡顿
perfetto-cli -t trace.perfetto-trace -p com.example.app frame jank

# 查看 CPU 利用率
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu utilization

# 从设备抓取 trace（需要 adb）
perfetto-cli trace start
perfetto-cli trace stop
```

## 全局选项

| 选项 | 说明 |
|------|------|
| `-t, --trace <path>` | trace 文件路径（必填） |
| `-p, --process <name>` | 进程名过滤 |
| `-f, --format <type>` | 输出格式：`json` / `table` / `text`（默认 `text`） |
| `-v, --verbose` | 详细输出 |
| `--tp-path <path>` | 自定义 trace_processor 二进制路径 |
| `--version` | 显示版本号 |

## 命令详解

### ANR 分析

检测 ANR（Application Not Responding）事件，定位根因。

```bash
# 检测 ANR 事件，输出严重性分级
perfetto-cli -t trace.perfetto-trace -p com.example.app anr detect

# 指定最小持续时间过滤
perfetto-cli -t trace.perfetto-trace -p com.example.app anr detect --min-duration 3000

# 指定时间范围
perfetto-cli -t trace.perfetto-trace -p com.example.app anr detect --time-range 0,10000

# ANR 多信号根因分析（需指定 ANR 时间戳）
perfetto-cli -t trace.perfetto-trace -p com.example.app anr root-cause --anr-timestamp 5000

# 自定义分析窗口（默认 5000ms）
perfetto-cli -t trace.perfetto-trace -p com.example.app anr root-cause --anr-timestamp 5000 --window 8000
```

### 帧性能分析

分析帧渲染性能，检测卡顿帧。

```bash
# 检测卡顿帧（严重性：SMOOTH / JANK / BIG_JANK / HUGE_JANK）
perfetto-cli -t trace.perfetto-trace -p com.example.app frame jank

# 自定义卡顿阈值（默认 16ms）
perfetto-cli -t trace.perfetto-trace -p com.example.app frame jank --threshold 16

# 按严重性过滤
perfetto-cli -t trace.perfetto-trace -p com.example.app frame jank --severity BIG_JANK

# 帧性能概要（含评级）
perfetto-cli -t trace.perfetto-trace -p com.example.app frame summary
```

### CPU 分析

线程级 CPU 利用率统计、热点函数定位、线程竞争分析。

```bash
# 各线程 CPU 利用率
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu utilization

# 含 CPU 频率（DVFS）信息
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu utilization --include-frequency

# 按进程维度聚合
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu utilization --group-by process

# 主线程热点 slice（top-N）
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu hotspots --limit 30

# 指定最小耗时过滤
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu hotspots --min-duration 5

# 线程竞争分析
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu contention

# 指定最小阻塞时间（默认 50ms）
perfetto-cli -t trace.perfetto-trace -p com.example.app cpu contention --min-block 50
```

### 内存分析

内存泄漏检测和堆内存分析。

```bash
# 通过 RSS 增长趋势检测内存泄漏
perfetto-cli -t trace.perfetto-trace -p com.example.app memory leak

# 自定义增长阈值（默认 5 MB/min）
perfetto-cli -t trace.perfetto-trace -p com.example.app memory leak --growth-threshold 10

# 自定义检测时长（默认 60000ms）
perfetto-cli -t trace.perfetto-trace -p com.example.app memory leak --duration 120000

# 堆内存 Dominator Tree 分析
perfetto-cli -t trace.perfetto-trace -p com.example.app memory heap

# 限制显示类数量（默认 20）
perfetto-cli -t trace.perfetto-trace -p com.example.app memory heap --max-classes 50
```

### Binder 分析

Binder IPC 事务性能分析。

```bash
# Binder 事务分析
perfetto-cli -t trace.perfetto-trace -p com.example.app binder profile

# 指定最小延迟阈值（默认 10ms）
perfetto-cli -t trace.perfetto-trace -p com.example.app binder profile --min-latency 20

# 按 AIDL 接口分组
perfetto-cli -t trace.perfetto-trace -p com.example.app binder profile --group-by aidl

# 按服务进程分组
perfetto-cli -t trace.perfetto-trace -p com.example.app binder profile --group-by server_process
```

### SQL 查询

直接执行 PerfettoSQL 查询，搜索和分析 trace 数据。

```bash
# 执行 SQL 查询
perfetto-cli -t trace.perfetto-trace query sql --query "SELECT * FROM slice LIMIT 10"

# 从文件执行 SQL
perfetto-cli -t trace.perfetto-trace query sql --file query.sql

# 搜索 slice（支持 contains/exact/glob 模式）
perfetto-cli -t trace.perfetto-trace query find-slices --pattern "Choreographer"
perfetto-cli -t trace.perfetto-trace query find-slices --pattern "doFrame" --match-mode exact --limit 50

# 查看 slice 详细信息
perfetto-cli -t trace.perfetto-trace query slice-info --name "Choreographer#doFrame"
```

### Trace 采集

通过 adb 从设备采集 Perfetto trace。

```bash
# 使用默认配置开始采集（10s）
perfetto-cli trace start

# 自定义采集时长
perfetto-cli trace start --duration 30s

# 自定义缓冲区大小（默认 32MB）
perfetto-cli trace start --buffer-size 64mb

# 使用自定义 Perfetto 配置文件
perfetto-cli trace start --config my-config.pbtx

# 指定设备（多设备连接时）
perfetto-cli trace start -s <serial>

# 强制开始（停止已有会话）
perfetto-cli trace start --force

# 停止采集并拉取 trace 文件
perfetto-cli trace stop

# 指定输出目录
perfetto-cli trace stop -o ./traces

# 一键采集（start → 等待 → stop → pull）
perfetto-cli trace run --duration 15s -o ./traces
```

**默认采集配置：**

- 缓冲区：32MB 环形缓冲
- 数据源：ftrace (sched, power, binder, gpu_mem 等)、process_stats、sys_stats
- Atrace 分类：gfx, input, view, wm, am, dalvik, binder_driver, sched, freq, memory 等
- 采集时长：10s

#### Trace 采集选项

| 选项 | 说明 |
|------|------|
| `-c, --config <path>` | 自定义 Perfetto 配置文件（text protobuf 格式） |
| `-d, --duration <dur>` | 采集时长，如 `10s`、`5000ms`、`1m`（默认 10s） |
| `--buffer-size <size>` | 环形缓冲区大小，如 `32mb`、`65536kb`（默认 32mb） |
| `-s, --serial <serial>` | 设备序列号（多设备连接时必填） |
| `--force` | 强制开始，停止已有采集会话 |
| `-o, --output-dir <dir>` | trace 文件保存目录（默认当前目录） |

## 输出格式

通过 `-f, --format` 指定输出格式。

### text（默认）

人类友好的彩色终端输出，基于 [Rich](https://github.com/Textualize/rich) 渲染。包含状态标识、进程信息和结构化分析结果。

### table

ASCII 表格输出，适合对齐查看大量数据。列宽自动适配，过长内容截断显示。

### json

机器可读的 JSON 格式，适合脚本处理和管道组合。输出结构：

```json
{
  "processName": "com.example.app",
  "tracePath": "/path/to/trace.perfetto-trace",
  "success": true,
  "result": { ... },
  "error": null
}
```

## 命令速查表

| 领域 | 命令 | 说明 |
|------|------|------|
| `anr` | `detect` | ANR 事件检测与严重性分级 |
| `anr` | `root-cause` | ANR 多信号根因分析 |
| `frame` | `jank` | 帧卡顿检测（SMOOTH/JANK/BIG_JANK/HUGE_JANK） |
| `frame` | `summary` | 帧性能概要与评级 |
| `cpu` | `utilization` | 线程级 CPU 利用率（可含 DVFS） |
| `cpu` | `hotspots` | 主线程热点 slice（top-N） |
| `cpu` | `contention` | 线程竞争分析 |
| `memory` | `leak` | 基于 RSS 增长的内存泄漏检测 |
| `memory` | `heap` | 堆内存 Dominator Tree 分析 |
| `binder` | `profile` | Binder 事务性能分析 |
| `query` | `sql` | 执行任意 PerfettoSQL |
| `query` | `find-slices` | 按模式搜索 slice |
| `query` | `slice-info` | 获取 slice 详细信息 |
| `trace` | `start` | 开始设备 trace 采集 |
| `trace` | `stop` | 停止采集并拉取 trace |
| `trace` | `run` | 一键采集（start→等待→stop→pull） |

## 开发指南

### 环境搭建

```bash
# 克隆仓库
git clone https://github.com/SYKernel/perfetto-cli.git
cd perfetto-cli

# 安装开发依赖
pip install -e ".[dev]"
```

### 运行测试

```bash
# 运行全部测试
pytest

# 带覆盖率
pytest --cov=src/perfetto_cli

# 详细模式
pytest -v
```

### 代码检查

```bash
ruff check .
ruff format --check .
```

## 依赖

- Python >= 3.10
- [click](https://click.palletsprojects.com/) >= 8.0 — CLI 框架
- [rich](https://github.com/Textualize/rich) >= 13.0 — 终端美化输出
- [perfetto](https://pypi.org/project/perfetto/) >= 0.14.0 — Trace 处理（含 trace_processor）
- `adb` — 仅 `trace` 命令需要，须在 PATH 中

## 许可证

[MIT](LICENSE)
