from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from perfetto_cli.cli import cli
from perfetto_cli.core.trace_session import TraceSession


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def mock_session_dir(tmp_path):
    session_file = tmp_path / "trace-session.json"
    with (
        patch("perfetto_cli.core.trace_session.SESSION_DIR", tmp_path),
        patch("perfetto_cli.core.trace_session.SESSION_FILE", session_file),
        patch("perfetto_cli.commands.trace.load_session") as mock_load,
        patch("perfetto_cli.commands.trace.save_session") as mock_save,
        patch("perfetto_cli.commands.trace.clear_session") as mock_clear,
    ):
        yield {
            "tmp_path": tmp_path,
            "session_file": session_file,
            "load_session": mock_load,
            "save_session": mock_save,
            "clear_session": mock_clear,
        }


class TestTraceHelp:
    def test_trace_help(self, runner):
        result = runner.invoke(cli, ["trace", "--help"])
        assert result.exit_code == 0
        assert "start" in result.output
        assert "stop" in result.output

    def test_trace_start_help(self, runner):
        result = runner.invoke(cli, ["trace", "start", "--help"])
        assert result.exit_code == 0
        assert "--config" in result.output
        assert "--duration" in result.output
        assert "--buffer-size" in result.output
        assert "--serial" in result.output
        assert "--force" in result.output

    def test_trace_stop_help(self, runner):
        result = runner.invoke(cli, ["trace", "stop", "--help"])
        assert result.exit_code == 0
        assert "--output-dir" in result.output
        assert "--serial" in result.output


class TestTraceInCli:
    def test_trace_in_main_help(self, runner):
        result = runner.invoke(cli, ["--help"])
        assert "trace" in result.output


class TestTraceStartErrors:
    @patch(
        "perfetto_cli.commands.trace.check_adb_available",
        side_effect=Exception("adb not found in PATH"),
    )
    def test_adb_not_available(self, mock_check, runner, mock_session_dir):
        result = runner.invoke(cli, ["trace", "start"])
        assert result.exit_code != 0

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch(
        "perfetto_cli.commands.trace.resolve_device",
        side_effect=Exception("No devices connected"),
    )
    def test_no_device(self, mock_resolve, mock_check, runner, mock_session_dir):
        result = runner.invoke(cli, ["trace", "start"])
        assert result.exit_code != 0

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    def test_active_session_blocks(
        self, mock_resolve, mock_check, runner, mock_session_dir
    ):
        mock_session_dir["load_session"].return_value = TraceSession(
            pid=999,
            serial="DEV1",
            device_trace_path="/tmp/t.pb",
            start_time="2025-01-01T00:00:00",
        )
        result = runner.invoke(cli, ["trace", "start"])
        assert result.exit_code != 0
        assert (
            "Active trace session" in result.output or "active" in result.output.lower()
        )


class TestTraceStartSuccess:
    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    @patch("perfetto_cli.commands.trace.push_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    def test_start_default_config(
        self, mock_run, mock_push, mock_resolve, mock_check, runner, mock_session_dir
    ):
        mock_session_dir["load_session"].return_value = None
        mock_run.return_value = MagicMock(stdout="12345\n")
        result = runner.invoke(cli, ["trace", "start"])
        assert result.exit_code == 0
        assert "started" in result.output.lower() or "PID" in result.output
        mock_session_dir["save_session"].assert_called_once()

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    @patch("perfetto_cli.commands.trace.push_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    @patch("perfetto_cli.commands.trace.is_session_active", return_value=True)
    @patch("perfetto_cli.commands.trace.kill_process")
    def test_start_force(
        self,
        mock_kill,
        mock_active,
        mock_run,
        mock_push,
        mock_resolve,
        mock_check,
        runner,
        mock_session_dir,
    ):
        mock_session_dir["load_session"].return_value = TraceSession(
            pid=888,
            serial="DEV1",
            device_trace_path="/tmp/t.pb",
            start_time="2025-01-01",
        )
        mock_run.return_value = MagicMock(stdout="54321\n")
        result = runner.invoke(cli, ["trace", "start", "--force"])
        assert result.exit_code == 0
        mock_kill.assert_called_once()


class TestTraceStopErrors:
    def test_no_session(self, runner, mock_session_dir):
        mock_session_dir["load_session"].return_value = None
        result = runner.invoke(cli, ["trace", "stop"])
        assert result.exit_code != 0
        assert "No active" in result.output or "no active" in result.output.lower()


class TestTraceStopSuccess:
    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.is_process_running", return_value=True)
    @patch("perfetto_cli.commands.trace.kill_process")
    @patch("perfetto_cli.commands.trace.pull_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    def test_stop_normal(
        self,
        mock_run_adb,
        mock_pull,
        mock_kill,
        mock_running,
        mock_check,
        runner,
        mock_session_dir,
        tmp_path,
    ):
        mock_session_dir["load_session"].return_value = TraceSession(
            pid=123,
            serial="DEV1",
            device_trace_path="/data/local/tmp/trace.pb",
            start_time="2025-01-01T00:00:00",
        )

        def fake_pull(remote, local, serial=None):
            from pathlib import Path

            Path(local).write_bytes(b"\x00" * 1024)

        mock_pull.side_effect = fake_pull
        result = runner.invoke(cli, ["trace", "stop", "-o", str(tmp_path)])
        assert result.exit_code == 0
        assert "saved" in result.output.lower() or "Trace saved" in result.output
        mock_kill.assert_called_once()
        mock_session_dir["clear_session"].assert_called_once()

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.is_process_running", return_value=False)
    @patch("perfetto_cli.commands.trace.pull_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    def test_stop_process_already_exited(
        self,
        mock_run_adb,
        mock_pull,
        mock_running,
        mock_check,
        runner,
        mock_session_dir,
        tmp_path,
    ):
        mock_session_dir["load_session"].return_value = TraceSession(
            pid=123,
            serial="DEV1",
            device_trace_path="/data/local/tmp/trace.pb",
            start_time="2025-01-01T00:00:00",
        )

        def fake_pull(remote, local, serial=None):
            from pathlib import Path

            Path(local).write_bytes(b"\x00" * 512)

        mock_pull.side_effect = fake_pull
        result = runner.invoke(cli, ["trace", "stop", "-o", str(tmp_path)])
        assert result.exit_code == 0
        assert "already exited" in result.output.lower()


class TestTraceRunHelp:
    def test_run_help(self, runner):
        result = runner.invoke(cli, ["trace", "run", "--help"])
        assert result.exit_code == 0
        assert "--duration" in result.output
        assert "--output" in result.output
        assert "--config" in result.output
        assert "--buffer-size" in result.output
        assert "--serial" in result.output
        assert "--force" in result.output

    def test_run_in_trace_group(self, runner):
        result = runner.invoke(cli, ["trace", "--help"])
        assert "run" in result.output


class TestTraceRunErrors:
    @patch(
        "perfetto_cli.commands.trace.check_adb_available",
        side_effect=Exception("adb not found in PATH"),
    )
    def test_adb_not_available(self, mock_check, runner, mock_session_dir):
        result = runner.invoke(cli, ["trace", "run"])
        assert result.exit_code != 0

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    def test_active_session_blocks(
        self, mock_resolve, mock_check, runner, mock_session_dir
    ):
        mock_session_dir["load_session"].return_value = TraceSession(
            pid=999,
            serial="DEV1",
            device_trace_path="/tmp/t.pb",
            start_time="2025-01-01T00:00:00",
        )
        result = runner.invoke(cli, ["trace", "run"])
        assert result.exit_code != 0
        assert (
            "Active trace session" in result.output or "active" in result.output.lower()
        )


class TestTraceRunSuccess:
    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    @patch("perfetto_cli.commands.trace.push_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    @patch("perfetto_cli.commands.trace.is_process_running", return_value=False)
    @patch("perfetto_cli.commands.trace.pull_file")
    @patch("perfetto_cli.commands.trace.time")
    def test_run_default(
        self,
        mock_time,
        mock_pull,
        mock_running,
        mock_run_adb,
        mock_push,
        mock_resolve,
        mock_check,
        runner,
        mock_session_dir,
        tmp_path,
    ):
        mock_session_dir["load_session"].return_value = None
        mock_run_adb.return_value = MagicMock(stdout="12345\n")
        mock_time.sleep = MagicMock()

        def fake_pull(remote, local, serial=None):
            from pathlib import Path

            Path(local).write_bytes(b"\x00" * 2048)

        mock_pull.side_effect = fake_pull
        result = runner.invoke(
            cli,
            ["trace", "run", "-d", "1s", "-o", str(tmp_path / "out.perfetto-trace")],
        )
        assert result.exit_code == 0
        assert "Trace saved" in result.output or "saved" in result.output.lower()
        mock_session_dir["save_session"].assert_called_once()
        mock_session_dir["clear_session"].assert_called_once()

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    @patch("perfetto_cli.commands.trace.push_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    @patch("perfetto_cli.commands.trace.is_process_running", return_value=True)
    @patch("perfetto_cli.commands.trace.kill_process")
    @patch("perfetto_cli.commands.trace.pull_file")
    @patch("perfetto_cli.commands.trace.time")
    def test_run_kills_process(
        self,
        mock_time,
        mock_pull,
        mock_kill,
        mock_running,
        mock_run_adb,
        mock_push,
        mock_resolve,
        mock_check,
        runner,
        mock_session_dir,
        tmp_path,
    ):
        mock_session_dir["load_session"].return_value = None
        mock_run_adb.return_value = MagicMock(stdout="12345\n")
        mock_time.sleep = MagicMock()

        def fake_pull(remote, local, serial=None):
            from pathlib import Path

            Path(local).write_bytes(b"\x00" * 2048)

        mock_pull.side_effect = fake_pull
        result = runner.invoke(
            cli,
            ["trace", "run", "-d", "1s", "-o", str(tmp_path / "out.perfetto-trace")],
        )
        assert result.exit_code == 0
        mock_kill.assert_called_once()

    @patch("perfetto_cli.commands.trace.check_adb_available")
    @patch("perfetto_cli.commands.trace.resolve_device", return_value="DEV1")
    @patch("perfetto_cli.commands.trace.push_file")
    @patch("perfetto_cli.commands.trace.run_adb_command")
    @patch("perfetto_cli.commands.trace.is_process_running", return_value=False)
    @patch("perfetto_cli.commands.trace.pull_file")
    @patch("perfetto_cli.commands.trace.time")
    def test_run_output_to_directory(
        self,
        mock_time,
        mock_pull,
        mock_running,
        mock_run_adb,
        mock_push,
        mock_resolve,
        mock_check,
        runner,
        mock_session_dir,
        tmp_path,
    ):
        mock_session_dir["load_session"].return_value = None
        mock_run_adb.return_value = MagicMock(stdout="12345\n")
        mock_time.sleep = MagicMock()

        def fake_pull(remote, local, serial=None):
            from pathlib import Path

            Path(local).write_bytes(b"\x00" * 2048)

        mock_pull.side_effect = fake_pull
        out_dir = tmp_path / "traces"
        out_dir.mkdir()
        result = runner.invoke(
            cli, ["trace", "run", "-d", "1s", "-o", str(out_dir) + "/"]
        )
        assert result.exit_code == 0
        assert "Trace saved" in result.output
