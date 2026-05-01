from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from perfetto_cli.core.adb import (
    AdbError,
    AdbNotFoundError,
    DeviceInfo,
    MultipleDevicesError,
    NoDeviceError,
    check_adb_available,
    is_process_running,
    kill_process,
    list_devices,
    pull_file,
    push_file,
    resolve_device,
    run_adb_command,
)


class TestCheckAdbAvailable:
    @patch("perfetto_cli.core.adb.shutil.which", return_value="/usr/bin/adb")
    def test_adb_found(self, mock_which):
        assert check_adb_available() == "/usr/bin/adb"

    @patch("perfetto_cli.core.adb.shutil.which", return_value=None)
    def test_adb_not_found(self, mock_which):
        with pytest.raises(AdbNotFoundError, match="adb not found"):
            check_adb_available()


class TestRunAdbCommand:
    @patch("perfetto_cli.core.adb.subprocess.run")
    def test_success(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["adb", "devices"], returncode=0, stdout="output", stderr=""
        )
        result = run_adb_command(["devices"])
        assert result.stdout == "output"
        mock_run.assert_called_once()

    @patch("perfetto_cli.core.adb.subprocess.run")
    def test_with_serial(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="ok", stderr=""
        )
        run_adb_command(["shell", "ls"], serial="ABC123")
        call_args = mock_run.call_args[0][0]
        assert call_args == ["adb", "-s", "ABC123", "shell", "ls"]

    @patch("perfetto_cli.core.adb.subprocess.run")
    def test_failure_raises(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["adb", "fail"], returncode=1, stdout="", stderr="error msg"
        )
        with pytest.raises(AdbError, match="adb command failed"):
            run_adb_command(["fail"])

    @patch("perfetto_cli.core.adb.subprocess.run")
    def test_failure_no_check(self, mock_run):
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=1, stdout="", stderr="err"
        )
        result = run_adb_command(["fail"], check=False)
        assert result.returncode == 1

    @patch("perfetto_cli.core.adb.subprocess.run", side_effect=FileNotFoundError)
    def test_adb_not_found(self, mock_run):
        with pytest.raises(AdbNotFoundError):
            run_adb_command(["devices"])

    @patch(
        "perfetto_cli.core.adb.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd="adb", timeout=5),
    )
    def test_timeout(self, mock_run):
        with pytest.raises(AdbError, match="timed out"):
            run_adb_command(["shell", "sleep", "100"], timeout=5)


class TestListDevices:
    @patch("perfetto_cli.core.adb.run_adb_command")
    @patch("perfetto_cli.core.adb.check_adb_available", return_value="/usr/bin/adb")
    def test_single_device(self, mock_check, mock_run):
        mock_run.return_value = MagicMock(
            stdout="List of devices attached\nABC123\tdevice usb:1-1 product:pixel model:Pixel transport_id:1\n\n"
        )
        devices = list_devices()
        assert len(devices) == 1
        assert devices[0].serial == "ABC123"

    @patch("perfetto_cli.core.adb.run_adb_command")
    @patch("perfetto_cli.core.adb.check_adb_available", return_value="/usr/bin/adb")
    def test_no_devices(self, mock_check, mock_run):
        mock_run.return_value = MagicMock(stdout="List of devices attached\n\n")
        devices = list_devices()
        assert len(devices) == 0

    @patch("perfetto_cli.core.adb.run_adb_command")
    @patch("perfetto_cli.core.adb.check_adb_available", return_value="/usr/bin/adb")
    def test_multiple_devices(self, mock_check, mock_run):
        mock_run.return_value = MagicMock(
            stdout="List of devices attached\nDEV1\tdevice\nDEV2\tdevice\n\n"
        )
        devices = list_devices()
        assert len(devices) == 2


class TestResolveDevice:
    def test_explicit_serial(self):
        assert resolve_device("MY_SERIAL") == "MY_SERIAL"

    @patch("perfetto_cli.core.adb.list_devices", return_value=[])
    def test_no_devices(self, mock_list):
        with pytest.raises(NoDeviceError):
            resolve_device()

    @patch("perfetto_cli.core.adb.list_devices")
    def test_single_device(self, mock_list):
        mock_list.return_value = [DeviceInfo(serial="ONLY", state="device")]
        assert resolve_device() == "ONLY"

    @patch("perfetto_cli.core.adb.list_devices")
    def test_multiple_devices(self, mock_list):
        mock_list.return_value = [
            DeviceInfo(serial="A", state="device"),
            DeviceInfo(serial="B", state="device"),
        ]
        with pytest.raises(MultipleDevicesError):
            resolve_device()


class TestFileOps:
    @patch("perfetto_cli.core.adb.run_adb_command")
    def test_push_file(self, mock_run):
        push_file("/local/file", "/remote/file", serial="S1")
        mock_run.assert_called_once_with(
            ["push", "/local/file", "/remote/file"], serial="S1", timeout=60
        )

    @patch("perfetto_cli.core.adb.run_adb_command")
    def test_pull_file(self, mock_run):
        pull_file("/remote/trace", "/local/trace", serial="S1")
        mock_run.assert_called_once_with(
            ["pull", "/remote/trace", "/local/trace"], serial="S1", timeout=120
        )


class TestProcessOps:
    @patch("perfetto_cli.core.adb.run_adb_command")
    def test_process_running(self, mock_run):
        mock_run.return_value = MagicMock(stdout="alive\n")
        assert is_process_running(1234, serial="S1") is True

    @patch("perfetto_cli.core.adb.run_adb_command")
    def test_process_not_running(self, mock_run):
        mock_run.return_value = MagicMock(stdout="dead\n")
        assert is_process_running(1234) is False

    @patch("perfetto_cli.core.adb.run_adb_command")
    def test_kill_process(self, mock_run):
        kill_process(5678, serial="S1")
        mock_run.assert_called_once_with(
            ["shell", "kill", "5678"], serial="S1", check=False
        )
