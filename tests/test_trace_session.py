from __future__ import annotations

from unittest.mock import patch

import pytest

from perfetto_cli.core.trace_session import (
    TraceSession,
    clear_session,
    is_session_active,
    load_session,
    save_session,
)


@pytest.fixture
def session_dir(tmp_path):
    session_file = tmp_path / "trace-session.json"
    with (
        patch("perfetto_cli.core.trace_session.SESSION_DIR", tmp_path),
        patch("perfetto_cli.core.trace_session.SESSION_FILE", session_file),
    ):
        yield tmp_path, session_file


class TestTraceSession:
    def test_create(self):
        session = TraceSession.create(
            pid=123, serial="DEV1", device_trace_path="/data/local/tmp/trace.pb"
        )
        assert session.pid == 123
        assert session.serial == "DEV1"
        assert session.start_time

    def test_round_trip(self):
        session = TraceSession(
            pid=42,
            serial="S1",
            device_trace_path="/tmp/t.pb",
            start_time="2025-01-01T00:00:00",
        )
        d = session.to_dict()
        restored = TraceSession.from_dict(d)
        assert restored.pid == session.pid
        assert restored.serial == session.serial
        assert restored.device_trace_path == session.device_trace_path
        assert restored.start_time == session.start_time


class TestSessionPersistence:
    def test_save_and_load(self, session_dir):
        _, session_file = session_dir
        session = TraceSession.create(
            pid=100, serial="DEV", device_trace_path="/tmp/trace.pb"
        )
        save_session(session)
        assert session_file.exists()

        loaded = load_session()
        assert loaded is not None
        assert loaded.pid == 100
        assert loaded.serial == "DEV"

    def test_load_missing(self, session_dir):
        assert load_session() is None

    def test_load_corrupted(self, session_dir):
        _, session_file = session_dir
        session_file.write_text("not json")
        assert load_session() is None

    def test_clear(self, session_dir):
        _, session_file = session_dir
        session = TraceSession.create(pid=1, serial="S", device_trace_path="/tmp/t.pb")
        save_session(session)
        assert session_file.exists()

        clear_session()
        assert not session_file.exists()

    def test_clear_missing(self, session_dir):
        clear_session()


class TestIsSessionActive:
    @patch("perfetto_cli.core.trace_session.is_process_running", return_value=True)
    def test_active(self, mock_running):
        session = TraceSession(
            pid=42, serial="S1", device_trace_path="/tmp/t.pb", start_time="now"
        )
        assert is_session_active(session) is True
        mock_running.assert_called_once_with(42, serial="S1")

    @patch("perfetto_cli.core.trace_session.is_process_running", return_value=False)
    def test_inactive(self, mock_running):
        session = TraceSession(
            pid=42, serial="S1", device_trace_path="/tmp/t.pb", start_time="now"
        )
        assert is_session_active(session) is False
