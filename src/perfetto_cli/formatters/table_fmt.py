from __future__ import annotations


from rich.table import Table
from rich.console import Console

from perfetto_cli.types import CommandResult, RenderConfig

MAX_TEXT_WIDTH = 40


def _truncate(value: str, max_len: int) -> str:
    if len(value) <= max_len:
        return value
    return value[: max_len - 1] + "…"


def format_table(
    result: CommandResult, render_config: RenderConfig | None = None
) -> str:
    console = Console(file=None, force_terminal=False, no_color=True)

    if not result.success and result.error:
        table = Table(title="Error")
        table.add_column("Field", justify="left")
        table.add_column("Value", justify="left")
        table.add_row("Code", result.error.code)
        table.add_row("Message", result.error.message)
        if result.error.details:
            table.add_row("Details", _truncate(result.error.details, MAX_TEXT_WIDTH))
        with console.capture() as capture:
            console.print(table)
        return capture.get().rstrip()

    data = result.result
    columns: list[dict[str, str]] = []

    if render_config and render_config.table_columns:
        for col in render_config.table_columns:
            columns.append({"key": col.key, "label": col.label, "align": col.align})
    else:
        for key in data:
            columns.append({"key": key, "label": key, "align": "left"})

    table = Table()
    for col in columns:
        justify = "right" if col["align"] == "right" else "left"
        table.add_column(col["label"], justify=justify)

    row_values: list[str] = []
    for col in columns:
        val = data.get(col["key"])
        if val is None:
            row_values.append("")
        else:
            s = str(val)
            if col["align"] == "left":
                s = _truncate(s, MAX_TEXT_WIDTH)
            row_values.append(s)
    table.add_row(*row_values)

    with console.capture() as capture:
        console.print(table)
    return capture.get().rstrip()
