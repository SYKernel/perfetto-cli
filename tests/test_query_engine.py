import pytest
from unittest.mock import MagicMock

from perfetto_cli.core.query_engine import execute_query, execute_with_fallback


class TestExecuteQuery:
    def test_valid_sql(self):
        tp = MagicMock()
        tp.query.return_value = [{"col1": 1, "col2": "hello"}]
        result = execute_query(tp, "SELECT 1")
        assert len(result) == 1
        assert result[0]["col1"] == 1

    def test_invalid_sql_empty(self):
        tp = MagicMock()
        with pytest.raises(ValueError, match="Invalid SQL"):
            execute_query(tp, "")


class TestExecuteWithFallback:
    def test_primary_succeeds(self):
        tp = MagicMock()
        tp.query.return_value = [{"x": 1}]
        result = execute_with_fallback(tp, "SELECT 1", "SELECT 2")
        assert result == [{"x": 1}]
        tp.query.assert_called_once_with("SELECT 1")

    def test_fallback_on_primary_failure(self):
        tp = MagicMock()
        tp.query.side_effect = [Exception("module not found"), [{"x": 2}]]
        result = execute_with_fallback(tp, "primary", "fallback")
        assert result == [{"x": 2}]
        assert tp.query.call_count == 2
