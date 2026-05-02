from __future__ import annotations

import os
import sys

import click

from perfetto_cli import __version__
from perfetto_cli.types import ExitCode, CommandResult, RenderConfig
from perfetto_cli.core.trace_processor import TraceProcessorWrapper
from perfetto_cli.formatters import format_output, output_error


class AppContext:
    def __init__(self) -> None:
        self.trace: str = ""
        self.process: str | None = None
        self.format: str = "text"
        self.verbose: bool = False
        self.tp_path: str | None = None
        self.tp: TraceProcessorWrapper | None = None

    def output(
        self, result: CommandResult, render_config: RenderConfig | None = None
    ) -> None:
        if not result.success:
            if self.format == "json":
                sys.stdout.write(format_output(result, "json", render_config) + "\n")
            else:
                if result.error:
                    output_error(
                        result.error.code, result.error.message, result.error.details
                    )
            exit_code = (
                ExitCode.USER_ERROR
                if result.error and result.error.code == "INVALID_QUERY"
                else ExitCode.QUERY_FAILED
            )
            sys.exit(exit_code)
            return
        sys.stdout.write(format_output(result, self.format, render_config) + "\n")

    def log(self, msg: str) -> None:
        if self.verbose:
            sys.stderr.write(f"[verbose] {msg}\n")


pass_ctx = click.make_pass_decorator(AppContext, ensure=True)


@click.group()
@click.version_option(version=__version__, prog_name="perfetto-cli")
@click.option("-t", "--trace", required=False, help="Trace file path")
@click.option("-p", "--process", default=None, help="Process name filter")
@click.option(
    "-f",
    "--format",
    "fmt",
    type=click.Choice(["json", "table", "text"]),
    default="text",
    help="Output format",
)
@click.option("-v", "--verbose", is_flag=True, help="Verbose output")
@click.option("--tp-path", default=None, help="Custom trace_processor binary path")
@click.pass_context
def cli(
    ctx: click.Context,
    trace: str | None,
    process: str | None,
    fmt: str,
    verbose: bool,
    tp_path: str | None,
) -> None:
    """Perfetto trace analysis CLI"""
    app = ctx.ensure_object(AppContext)
    app.format = fmt
    app.verbose = verbose
    app.tp_path = tp_path
    app.process = process

    if trace:
        app.trace = trace
        if not os.path.isfile(trace):
            click.echo(f"Error: trace file not found: {trace}", err=True)
            sys.exit(ExitCode.USER_ERROR)
        try:
            app.log(f"Opening trace: {trace}")
            app.tp = TraceProcessorWrapper(trace, tp_path=tp_path)
            app.log("TraceProcessor ready")
        except Exception as e:
            click.echo(f"Error: failed to start Trace Processor: {e}", err=True)
            sys.exit(ExitCode.INTERNAL_ERROR)

    @ctx.call_on_close
    def cleanup() -> None:
        if app.tp is not None:
            app.tp.close()


def require_trace(app: AppContext) -> TraceProcessorWrapper:
    if not app.trace:
        click.echo("Error: --trace <path> is required", err=True)
        sys.exit(ExitCode.USER_ERROR)
    if app.tp is None:
        click.echo("Error: TraceProcessor not initialized", err=True)
        sys.exit(ExitCode.INTERNAL_ERROR)
    return app.tp


def require_process(app: AppContext) -> str:
    if not app.process:
        click.echo("Error: --process is required", err=True)
        sys.exit(ExitCode.USER_ERROR)
    return app.process


# Register command groups
from perfetto_cli.commands.anr import anr  # noqa: E402
from perfetto_cli.commands.frame import frame  # noqa: E402
from perfetto_cli.commands.cpu import cpu  # noqa: E402
from perfetto_cli.commands.memory import memory  # noqa: E402
from perfetto_cli.commands.binder import binder  # noqa: E402
from perfetto_cli.commands.query import query  # noqa: E402
from perfetto_cli.commands.trace import trace  # noqa: E402
from perfetto_cli.commands.skills import skills  # noqa: E402

cli.add_command(anr)
cli.add_command(frame)
cli.add_command(cpu)
cli.add_command(memory)
cli.add_command(binder)
cli.add_command(query)
cli.add_command(trace)
cli.add_command(skills)


def main() -> None:
    try:
        cli(standalone_mode=False)
    except SystemExit as e:
        sys.exit(e.code)
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(ExitCode.INTERNAL_ERROR)
