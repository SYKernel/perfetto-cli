from __future__ import annotations

import signal
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import click

from perfetto_cli.core.adb import (
    AdbError,
    AdbNotFoundError,
    MultipleDevicesError,
    NoDeviceError,
    check_adb_available,
    is_process_running,
    kill_process,
    pull_file,
    push_file,
    resolve_device,
    run_adb_command,
)
from perfetto_cli.core.trace_config import load_trace_config, _parse_duration
from perfetto_cli.core.trace_session import (
    TraceSession,
    clear_session,
    is_session_active,
    load_session,
    save_session,
)
from perfetto_cli.types import ExitCode


def _abort(message: str, exit_code: int = ExitCode.USER_ERROR) -> None:
    click.echo(f"Error: {message}", err=True)
    sys.exit(exit_code)


@click.group("trace")
def trace() -> None:
    """Capture Perfetto traces from Android devices"""


@trace.command("start")
@click.option(
    "-c",
    "--config",
    "config_path",
    default=None,
    help="Custom perfetto trace config file (text protobuf)",
)
@click.option(
    "-d", "--duration", default=None, help="Trace duration (e.g., 10s, 5000ms, 1m)"
)
@click.option(
    "--buffer-size", default=None, help="Ring buffer size (e.g., 32mb, 65536kb)"
)
@click.option("-s", "--serial", default=None, help="Device serial number")
@click.option(
    "--force", is_flag=True, help="Force start, stopping any existing session"
)
def trace_start(
    config_path: str | None,
    duration: str | None,
    buffer_size: str | None,
    serial: str | None,
    force: bool,
) -> None:
    """Start Perfetto trace capture on device"""
    try:
        check_adb_available()
    except AdbNotFoundError as e:
        _abort(str(e))

    try:
        device_serial = resolve_device(serial)
    except NoDeviceError as e:
        _abort(str(e))
    except MultipleDevicesError as e:
        lines = ["Multiple devices connected. Use -s <serial> to specify:"]
        for d in e.devices:
            lines.append(f"  {d.serial}  {d.description}")
        _abort("\n".join(lines))

    existing = load_session()
    if existing is not None:
        if force:
            click.echo(f"Stopping existing session (PID {existing.pid})...")
            if is_session_active(existing):
                kill_process(existing.pid, serial=existing.serial)
            clear_session()
        else:
            _abort(
                f"Active trace session exists (PID {existing.pid}, started {existing.start_time}). "
                "Run 'trace stop' first or use --force to override."
            )

    try:
        config_text = load_trace_config(config_path, duration, buffer_size)
    except FileNotFoundError as e:
        _abort(str(e))

    with tempfile.NamedTemporaryFile(mode="w", suffix=".pbtx", delete=False) as f:
        f.write(config_text)
        local_config = f.name

    remote_config = "/data/local/tmp/perfetto-cli-config.pbtx"
    device_trace_path = "/data/misc/perfetto-traces/perfetto-cli-trace.perfetto-trace"

    try:
        push_file(local_config, remote_config, serial=device_serial)
    except AdbError as e:
        _abort(f"Failed to push config to device: {e}", ExitCode.INTERNAL_ERROR)
    finally:
        Path(local_config).unlink(missing_ok=True)

    run_adb_command(
        ["shell", "rm", "-f", device_trace_path],
        serial=device_serial,
        check=False,
    )

    try:
        result = run_adb_command(
            [
                "shell",
                f"cat {remote_config} | perfetto --txt -c - -o {device_trace_path} --background",
            ],
            serial=device_serial,
            timeout=15,
        )
    except AdbError as e:
        _abort(f"Failed to start perfetto on device: {e}", ExitCode.INTERNAL_ERROR)

    pid_text = (
        result.stdout.strip().splitlines()[-1].strip() if result.stdout.strip() else ""
    )
    try:
        pid = int(pid_text)
    except ValueError:
        _abort(
            f"Failed to parse perfetto PID from device output: {result.stdout.strip()}",
            ExitCode.INTERNAL_ERROR,
        )

    session = TraceSession.create(
        pid=pid,
        serial=device_serial,
        device_trace_path=device_trace_path,
    )
    save_session(session)

    click.echo(f"Trace capture started on device {device_serial}")
    click.echo(f"  PID: {pid}")
    click.echo(f"  Started: {session.start_time}")
    if duration:
        click.echo(f"  Duration: {duration}")
    click.echo("\nRun 'perfetto-cli trace stop' to stop and save the trace.")


@trace.command("stop")
@click.option(
    "-o",
    "--output-dir",
    default=".",
    help="Directory to save trace file (default: current directory)",
)
@click.option("-s", "--serial", default=None, help="Device serial number")
def trace_stop(output_dir: str, serial: str | None) -> None:
    """Stop Perfetto trace capture and pull trace file"""
    session = load_session()
    if session is None:
        _abort("No active trace session. Start one with 'perfetto-cli trace start'.")

    try:
        check_adb_available()
    except AdbNotFoundError as e:
        _abort(str(e))

    device_serial = serial or session.serial
    process_alive = is_process_running(session.pid, serial=device_serial)

    if process_alive:
        click.echo(f"Stopping perfetto (PID {session.pid})...")
        kill_process(session.pid, serial=device_serial)
    else:
        click.echo("Perfetto process already exited (duration limit or manual stop).")

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    local_trace = out_path / f"trace-{timestamp}.perfetto-trace"

    try:
        click.echo("Pulling trace file from device...")
        pull_file(session.device_trace_path, str(local_trace), serial=device_serial)
    except AdbError as e:
        clear_session()
        _abort(f"Failed to pull trace file: {e}", ExitCode.INTERNAL_ERROR)

    run_adb_command(
        ["shell", "rm", "-f", session.device_trace_path],
        serial=device_serial,
        check=False,
    )

    clear_session()

    size_mb = local_trace.stat().st_size / (1024 * 1024)
    click.echo(f"\nTrace saved: {local_trace.resolve()}")
    click.echo(f"  Size: {size_mb:.1f} MB")
    click.echo(f"  Started: {session.start_time}")
    click.echo(f"\nAnalyze with: perfetto-cli -t {local_trace} <command>")


@trace.command("run")
@click.option(
    "-c",
    "--config",
    "config_path",
    default=None,
    help="Custom perfetto trace config file (text protobuf)",
)
@click.option(
    "-d",
    "--duration",
    default="10s",
    show_default=True,
    help="Trace duration (e.g., 10s, 5000ms, 1m)",
)
@click.option(
    "--buffer-size", default=None, help="Ring buffer size (e.g., 32mb, 65536kb)"
)
@click.option(
    "-o",
    "--output",
    "output_path",
    default=None,
    help="Output trace file path (default: ./trace-<timestamp>.perfetto-trace)",
)
@click.option("-s", "--serial", default=None, help="Device serial number")
@click.option(
    "--force", is_flag=True, help="Force start, stopping any existing session"
)
def trace_run(
    config_path: str | None,
    duration: str,
    buffer_size: str | None,
    output_path: str | None,
    serial: str | None,
    force: bool,
) -> None:
    """Run a complete trace capture: start, wait, stop, and pull in one step"""
    try:
        check_adb_available()
    except AdbNotFoundError as e:
        _abort(str(e))

    try:
        device_serial = resolve_device(serial)
    except NoDeviceError as e:
        _abort(str(e))
    except MultipleDevicesError as e:
        lines = ["Multiple devices connected. Use -s <serial> to specify:"]
        for d in e.devices:
            lines.append(f"  {d.serial}  {d.description}")
        _abort("\n".join(lines))

    existing = load_session()
    if existing is not None:
        if force:
            click.echo(f"Stopping existing session (PID {existing.pid})...")
            if is_session_active(existing):
                kill_process(existing.pid, serial=existing.serial)
            clear_session()
        else:
            _abort(
                f"Active trace session exists (PID {existing.pid}, started {existing.start_time}). "
                "Run 'trace stop' first or use --force to override."
            )

    try:
        config_text = load_trace_config(config_path, duration, buffer_size)
    except FileNotFoundError as e:
        _abort(str(e))

    duration_ms = _parse_duration(duration)
    duration_sec = duration_ms / 1000.0

    with tempfile.NamedTemporaryFile(mode="w", suffix=".pbtx", delete=False) as f:
        f.write(config_text)
        local_config = f.name

    remote_config = "/data/local/tmp/perfetto-cli-config.pbtx"
    device_trace_path = "/data/misc/perfetto-traces/perfetto-cli-trace.perfetto-trace"

    try:
        push_file(local_config, remote_config, serial=device_serial)
    except AdbError as e:
        _abort(f"Failed to push config to device: {e}", ExitCode.INTERNAL_ERROR)
    finally:
        Path(local_config).unlink(missing_ok=True)

    run_adb_command(
        ["shell", "rm", "-f", device_trace_path],
        serial=device_serial,
        check=False,
    )

    try:
        result = run_adb_command(
            [
                "shell",
                f"cat {remote_config} | perfetto --txt -c - -o {device_trace_path} --background",
            ],
            serial=device_serial,
            timeout=15,
        )
    except AdbError as e:
        _abort(f"Failed to start perfetto on device: {e}", ExitCode.INTERNAL_ERROR)

    pid_text = (
        result.stdout.strip().splitlines()[-1].strip() if result.stdout.strip() else ""
    )
    try:
        pid = int(pid_text)
    except ValueError:
        _abort(
            f"Failed to parse perfetto PID from device output: {result.stdout.strip()}",
            ExitCode.INTERNAL_ERROR,
        )

    session = TraceSession.create(
        pid=pid,
        serial=device_serial,
        device_trace_path=device_trace_path,
    )
    save_session(session)

    click.echo(f"Trace capture started on device {device_serial} (PID: {pid})")
    click.echo(f"Duration: {duration} — waiting for trace to complete...")

    interrupted = False

    def _handle_sigint(signum: int, frame: object) -> None:
        nonlocal interrupted
        interrupted = True

    original_handler = signal.signal(signal.SIGINT, _handle_sigint)

    try:
        elapsed = 0.0
        interval = 1.0
        while elapsed < duration_sec and not interrupted:
            remaining = duration_sec - elapsed
            click.echo(
                f"\r  Recording... {elapsed:.0f}s / {duration_sec:.0f}s",
                nl=False,
            )
            time.sleep(min(interval, remaining))
            elapsed += min(interval, remaining)
        click.echo(f"\r  Recording... {duration_sec:.0f}s / {duration_sec:.0f}s")
    finally:
        signal.signal(signal.SIGINT, original_handler)

    if interrupted:
        click.echo("\nInterrupted — stopping trace early...")

    if is_process_running(pid, serial=device_serial):
        click.echo("Stopping perfetto...")
        kill_process(pid, serial=device_serial)
        time.sleep(0.5)

    if output_path:
        local_trace = Path(output_path)
        if local_trace.is_dir() or output_path.endswith("/"):
            local_trace.mkdir(parents=True, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            local_trace = local_trace / f"trace-{timestamp}.perfetto-trace"
        else:
            local_trace.parent.mkdir(parents=True, exist_ok=True)
    else:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        local_trace = Path(f"trace-{timestamp}.perfetto-trace")

    try:
        click.echo("Pulling trace file from device...")
        pull_file(device_trace_path, str(local_trace), serial=device_serial)
    except AdbError as e:
        clear_session()
        _abort(f"Failed to pull trace file: {e}", ExitCode.INTERNAL_ERROR)

    run_adb_command(
        ["shell", "rm", "-f", device_trace_path],
        serial=device_serial,
        check=False,
    )

    clear_session()

    size_mb = local_trace.stat().st_size / (1024 * 1024)
    click.echo(f"\nTrace saved: {local_trace.resolve()}")
    click.echo(f"  Size: {size_mb:.1f} MB")
    click.echo(f"  Duration: {duration}")
    click.echo(f"\nAnalyze with: perfetto-cli -t {local_trace} <command>")
