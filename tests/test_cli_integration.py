import pytest
from click.testing import CliRunner
from perfetto_cli.cli import cli


@pytest.fixture
def runner():
    return CliRunner()


class TestCliBasic:
    def test_version(self, runner):
        result = runner.invoke(cli, ["--version"])
        assert result.exit_code == 0
        assert "0.2.0" in result.output

    def test_help(self, runner):
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "anr" in result.output
        assert "frame" in result.output
        assert "cpu" in result.output
        assert "memory" in result.output
        assert "binder" in result.output
        assert "query" in result.output

    def test_anr_help(self, runner):
        result = runner.invoke(cli, ["anr", "--help"])
        assert result.exit_code == 0
        assert "detect" in result.output
        assert "root-cause" in result.output

    def test_frame_help(self, runner):
        result = runner.invoke(cli, ["frame", "--help"])
        assert result.exit_code == 0
        assert "jank" in result.output
        assert "summary" in result.output

    def test_cpu_help(self, runner):
        result = runner.invoke(cli, ["cpu", "--help"])
        assert result.exit_code == 0
        assert "utilization" in result.output
        assert "hotspots" in result.output
        assert "contention" in result.output

    def test_memory_help(self, runner):
        result = runner.invoke(cli, ["memory", "--help"])
        assert result.exit_code == 0
        assert "leak" in result.output
        assert "heap" in result.output

    def test_binder_help(self, runner):
        result = runner.invoke(cli, ["binder", "--help"])
        assert result.exit_code == 0
        assert "profile" in result.output

    def test_query_help(self, runner):
        result = runner.invoke(cli, ["query", "--help"])
        assert result.exit_code == 0
        assert "sql" in result.output
        assert "find-slices" in result.output
        assert "slice-info" in result.output


class TestCliErrorHandling:
    def test_missing_trace_for_anr(self, runner):
        result = runner.invoke(cli, ["anr", "detect"])
        assert result.exit_code != 0

    def test_nonexistent_trace(self, runner):
        result = runner.invoke(
            cli, ["-t", "/nonexistent/trace.perfetto", "anr", "detect"]
        )
        assert result.exit_code != 0
        assert (
            "not found" in result.output.lower()
            or "not found" in (result.output + str(result.exception or "")).lower()
        )
