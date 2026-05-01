from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


class AdbError(Exception):
    pass


class AdbNotFoundError(AdbError):
    pass


class NoDeviceError(AdbError):
    pass


class MultipleDevicesError(AdbError):
    def __init__(self, devices: list[DeviceInfo]) -> None:
        self.devices = devices
        serials = ", ".join(d.serial for d in devices)
        super().__init__(
            f"Multiple devices connected: {serials}. Use -s <serial> to specify."
        )


@dataclass
class DeviceInfo:
    serial: str
    state: str
    description: str = ""


def check_adb_available() -> str:
    path = shutil.which("adb")
    if path is None:
        raise AdbNotFoundError(
            "adb not found in PATH. Install Android SDK Platform Tools "
            "or add the directory containing adb to your PATH."
        )
    return path


def run_adb_command(
    args: list[str],
    serial: str | None = None,
    timeout: float = 30,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    cmd = ["adb"]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if check and result.returncode != 0:
            raise AdbError(
                f"adb command failed: {' '.join(cmd)}\n{result.stderr.strip()}"
            )
        return result
    except FileNotFoundError:
        raise AdbNotFoundError("adb not found. Install Android SDK Platform Tools.")
    except subprocess.TimeoutExpired:
        raise AdbError(f"adb command timed out after {timeout}s: {' '.join(cmd)}")


def list_devices() -> list[DeviceInfo]:
    check_adb_available()
    result = run_adb_command(["devices", "-l"], check=False)
    devices: list[DeviceInfo] = []
    for line in result.stdout.strip().splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            desc = " ".join(parts[2:]) if len(parts) > 2 else ""
            devices.append(
                DeviceInfo(serial=parts[0], state=parts[1], description=desc)
            )
    return devices


def resolve_device(serial: str | None = None) -> str:
    if serial:
        return serial
    devices = list_devices()
    if not devices:
        raise NoDeviceError(
            "No devices connected. Connect a device via USB or start an emulator."
        )
    if len(devices) > 1:
        raise MultipleDevicesError(devices)
    return devices[0].serial


def push_file(local_path: str, remote_path: str, serial: str | None = None) -> None:
    run_adb_command(["push", local_path, remote_path], serial=serial, timeout=60)


def pull_file(remote_path: str, local_path: str, serial: str | None = None) -> None:
    run_adb_command(["pull", remote_path, local_path], serial=serial, timeout=120)


def is_process_running(pid: int, serial: str | None = None) -> bool:
    result = run_adb_command(
        ["shell", f"kill -0 {pid} 2>/dev/null && echo alive || echo dead"],
        serial=serial,
        check=False,
    )
    return "alive" in result.stdout


def kill_process(pid: int, serial: str | None = None) -> None:
    run_adb_command(["shell", "kill", str(pid)], serial=serial, check=False)
