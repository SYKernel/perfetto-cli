from perfetto_cli.utils.sql_helpers import (
    sql_escape,
    split_statements,
    is_valid_perfetto_sql,
    add_limit_if_missing,
    detect_last_statement_type,
    detect_statement_keyword,
)


class TestSqlEscape:
    def test_basic(self):
        assert sql_escape("it's") == "it''s"

    def test_no_quotes(self):
        assert sql_escape("hello") == "hello"

    def test_multiple(self):
        assert sql_escape("it's a 'test'") == "it''s a ''test''"


class TestSplitStatements:
    def test_single(self):
        assert split_statements("SELECT 1") == ["SELECT 1"]

    def test_multiple(self):
        assert split_statements("SELECT 1; SELECT 2") == ["SELECT 1", "SELECT 2"]

    def test_string_with_semicolon(self):
        stmts = split_statements("SELECT 'it''s a test; really'")
        assert len(stmts) == 1

    def test_line_comment(self):
        sql = "-- comment\nSELECT 1; SELECT 2"
        stmts = split_statements(sql)
        assert len(stmts) == 2

    def test_block_comment(self):
        sql = "/* comment; inside */ SELECT 1"
        stmts = split_statements(sql)
        assert len(stmts) == 1

    def test_empty(self):
        assert split_statements("") == []

    def test_trailing_semicolons(self):
        stmts = split_statements("SELECT 1;; ;")
        assert stmts == ["SELECT 1"]

    def test_double_quoted_identifier(self):
        stmts = split_statements('SELECT "col;name" FROM t')
        assert len(stmts) == 1


class TestIsValidPerfettoSql:
    def test_valid(self):
        ok, reason = is_valid_perfetto_sql("SELECT 1")
        assert ok is True
        assert reason is None

    def test_empty(self):
        ok, reason = is_valid_perfetto_sql("")
        assert ok is False
        assert "empty" in reason.lower()

    def test_whitespace_only(self):
        ok, reason = is_valid_perfetto_sql("   ")
        assert ok is False

    def test_too_many_statements(self):
        sql = "; ".join(f"SELECT {i}" for i in range(201))
        ok, reason = is_valid_perfetto_sql(sql)
        assert ok is False
        assert "Statement count" in reason

    def test_custom_limits(self):
        ok, reason = is_valid_perfetto_sql(
            "SELECT 1; SELECT 2; SELECT 3", max_statements=2
        )
        assert ok is False


class TestAddLimitIfMissing:
    def test_adds_limit(self):
        result = add_limit_if_missing("SELECT * FROM t")
        assert result.endswith("LIMIT 10000")

    def test_preserves_existing_limit(self):
        sql = "SELECT * FROM t LIMIT 5"
        assert add_limit_if_missing(sql) == sql

    def test_custom_limit(self):
        result = add_limit_if_missing("SELECT 1", limit=50)
        assert "LIMIT 50" in result

    def test_non_select(self):
        sql = "INCLUDE PERFETTO MODULE foo"
        assert add_limit_if_missing(sql) == sql

    def test_with_cte(self):
        sql = "WITH cte AS (SELECT 1) SELECT * FROM cte"
        result = add_limit_if_missing(sql)
        assert "LIMIT" in result

    def test_subquery_limit_not_top_level(self):
        sql = "SELECT * FROM (SELECT * FROM t LIMIT 5)"
        result = add_limit_if_missing(sql)
        assert result.endswith("LIMIT 10000")


class TestDetectLastStatementType:
    def test_select(self):
        assert detect_last_statement_type("SELECT 1") == "SELECT"

    def test_multi_statement(self):
        assert (
            detect_last_statement_type("INCLUDE PERFETTO MODULE foo; SELECT 1")
            == "SELECT"
        )

    def test_create(self):
        assert detect_last_statement_type("CREATE TABLE t (id INT)") == "CREATE"

    def test_empty(self):
        assert detect_last_statement_type("") is None

    def test_with_comments(self):
        assert detect_statement_keyword("-- comment\nSELECT 1") == "SELECT"
        assert detect_statement_keyword("/* block */ SELECT 1") == "SELECT"
