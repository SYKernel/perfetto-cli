from __future__ import annotations


from rich.console import Console

from perfetto_cli.types import CommandResult, RenderConfig


def format_text(
    result: CommandResult, render_config: RenderConfig | None = None
) -> str:
    lines: list[str] = []

    status = "[green]SUCCESS[/green]" if result.success else "[red]FAILED[/red]"
    lines.append(f"[bold]Process:[/bold] {result.process_name}  {status}")
    lines.append(f"[dim]Trace:[/dim] {result.trace_path}")
    lines.append("")

    if not result.success and result.error:
        lines.append(f"[red]Error [{result.error.code}]: {result.error.message}[/red]")
        if result.error.details:
            lines.append(f"[dim]  {result.error.details}[/dim]")
        return _render_markup("\n".join(lines))

    if render_config and render_config.text_renderer:
        lines.append(render_config.text_renderer(result.result))
        return _render_markup("\n".join(lines))

    entries = list(result.result.items())
    if not entries:
        lines.append("[dim](no result data)[/dim]")
        return _render_markup("\n".join(lines))

    lines.append("[bold]Results:[/bold]")
    for key, value in entries:
        if isinstance(value, (int, float)):
            lines.append(f"  [bold]{key}[/bold]: [cyan]{value}[/cyan]")
        else:
            lines.append(f"  [bold]{key}[/bold]: {value}")

    return _render_markup("\n".join(lines))


def _render_markup(text: str) -> str:
    console = Console(file=None, force_terminal=False, highlight=False, no_color=False)
    with console.capture() as capture:
        console.print(text, end="")
    return capture.get()
