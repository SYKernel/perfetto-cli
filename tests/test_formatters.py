import json
from perfetto_cli.types import CommandResult, ErrorInfo, RenderConfig, TableColumn
from perfetto_cli.formatters.json_fmt import format_json
from perfetto_cli.formatters.table_fmt import format_table
from perfetto_cli.formatters.text_fmt import format_text
from perfetto_cli.formatters import format_output


def _make_result(success=True, result=None, error=None):
    return CommandResult(
        process_name="com.example.app",
        trace_path="/tmp/trace.perfetto",
        success=success,
        result=result or {"key": "value"},
        error=error,
    )


class TestJsonFormatter:
    def test_success(self):
        r = _make_result()
        out = format_json(r)
        data = json.loads(out)
        assert data["success"] is True
        assert data["processName"] == "com.example.app"

    def test_error(self):
        r = _make_result(success=False, error=ErrorInfo("ERR", "something failed"))
        out = format_json(r)
        data = json.loads(out)
        assert data["success"] is False
        assert data["error"]["code"] == "ERR"


class TestTableFormatter:
    def test_success(self):
        r = _make_result(result={"col1": "val1", "col2": 42})
        out = format_table(r)
        assert "col1" in out
        assert "42" in out

    def test_error(self):
        r = _make_result(success=False, error=ErrorInfo("ERR", "fail"))
        out = format_table(r)
        assert "ERR" in out

    def test_custom_columns(self):
        config = RenderConfig(table_columns=[TableColumn("col1", "Column 1")])
        r = _make_result(result={"col1": "hello", "col2": "world"})
        out = format_table(r, config)
        assert "Column 1" in out


class TestTextFormatter:
    def test_success(self):
        r = _make_result()
        out = format_text(r)
        assert "com.example.app" in out
        assert "SUCCESS" in out

    def test_error(self):
        r = _make_result(success=False, error=ErrorInfo("ERR", "fail"))
        out = format_text(r)
        assert "FAILED" in out
        assert "ERR" in out

    def test_custom_renderer(self):
        config = RenderConfig(text_renderer=lambda r: f"Custom: {r.get('key')}")
        r = _make_result()
        out = format_text(r, config)
        assert "Custom: value" in out


class TestFormatOutput:
    def test_dispatch_json(self):
        r = _make_result()
        out = format_output(r, "json")
        assert json.loads(out)["success"] is True

    def test_dispatch_table(self):
        r = _make_result()
        out = format_output(r, "table")
        assert "key" in out

    def test_dispatch_text(self):
        r = _make_result()
        out = format_output(r, "text")
        assert "com.example.app" in out

    def test_dispatch_unknown(self):
        r = _make_result()
        out = format_output(r, "unknown")
        assert json.loads(out)["success"] is True
