from __future__ import annotations

import sys

from perfetto_cli.types import CommandResult, RenderConfig
from perfetto_cli.formatters.json_fmt import format_json
from perfetto_cli.formatters.table_fmt import format_table
from perfetto_cli.formatters.text_fmt import format_text


def format_output(
    result: CommandResult,
    fmt: str,
    render_config: RenderConfig | None = None,
) -> str:
    if fmt == "json":
        return format_json(result)
    if fmt == "table":
        return format_table(result, render_config)
    if fmt == "text":
        return format_text(result, render_config)
    return format_json(result)


def output_result(
    result: CommandResult,
    fmt: str,
    render_config: RenderConfig | None = None,
) -> None:
    sys.stdout.write(format_output(result, fmt, render_config) + "\n")


def output_error(error_code: str, message: str, details: str | None = None) -> None:
    lines = [f"Error [{error_code}]: {message}"]
    if details:
        lines.append(f"  {details}")
    sys.stderr.write("\n".join(lines) + "\n")
