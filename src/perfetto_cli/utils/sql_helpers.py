from __future__ import annotations

import os
import re


def sql_escape(value: str) -> str:
    return value.replace("'", "''")


def split_statements(sql_script: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False
    i = 0
    length = len(sql_script)

    while i < length:
        ch = sql_script[i]
        nxt = sql_script[i + 1] if i + 1 < length else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            current.append(ch)
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                current.append(ch)
                current.append(nxt)
                i += 2
                continue
            current.append(ch)
            i += 1
            continue

        if ch == "-" and nxt == "-" and not in_single and not in_double:
            in_line_comment = True
            current.append(ch)
            current.append(nxt)
            i += 2
            continue

        if ch == "/" and nxt == "*" and not in_single and not in_double:
            in_block_comment = True
            current.append(ch)
            current.append(nxt)
            i += 2
            continue

        if ch == "'" and not in_double:
            in_single = not in_single
            current.append(ch)
            i += 1
            continue

        if ch == '"' and not in_single:
            in_double = not in_double
            current.append(ch)
            i += 1
            continue

        if ch == ";" and not in_single and not in_double:
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
            i += 1
            continue

        current.append(ch)
        i += 1

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)

    return statements


def is_valid_perfetto_sql(
    sql: str,
    max_size: int | None = None,
    max_statements: int | None = None,
) -> tuple[bool, str | None]:
    _max_size = max_size or int(os.environ.get("PERFETTO_SQL_MAX_SIZE", 1024 * 1024))
    _max_stmts = max_statements or int(os.environ.get("PERFETTO_SQL_MAX_STMTS", 200))

    if not sql or not sql.strip():
        return False, "SQL is empty"

    byte_length = len(sql.encode("utf-8"))
    if byte_length > _max_size:
        return (
            False,
            f"SQL size ({byte_length} bytes) exceeds maximum allowed size ({_max_size} bytes)",
        )

    stmts = split_statements(sql)
    if len(stmts) > _max_stmts:
        return False, f"Statement count ({len(stmts)}) exceeds maximum ({_max_stmts})"

    return True, None


def detect_statement_keyword(stmt: str) -> str | None:
    i = 0
    length = len(stmt)

    while i < length:
        if stmt[i].isspace():
            i += 1
            continue
        if stmt[i] == "-" and i + 1 < length and stmt[i + 1] == "-":
            while i < length and stmt[i] != "\n":
                i += 1
            continue
        if stmt[i] == "/" and i + 1 < length and stmt[i + 1] == "*":
            i += 2
            while i + 1 < length and not (stmt[i] == "*" and stmt[i + 1] == "/"):
                i += 1
            i += 2
            continue
        break

    if i >= length:
        return None

    m = re.match(r"[A-Za-z_]+", stmt[i:])
    return m.group(0).upper() if m else None


def detect_last_statement_type(sql: str) -> str | None:
    stmts = split_statements(sql)
    if not stmts:
        return None
    return detect_statement_keyword(stmts[-1])


def _has_top_level_limit(sql: str) -> bool:
    depth = 0
    in_single = False
    in_double = False
    in_line_comment = False
    in_block_comment = False

    i = 0
    while i < len(sql):
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 1
            i += 1
            continue
        if ch == "-" and nxt == "-" and not in_single and not in_double:
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*" and not in_single and not in_double:
            in_block_comment = True
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
            i += 1
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            i += 1
            continue
        if in_single or in_double:
            i += 1
            continue

        if ch == "(":
            depth += 1
        if ch == ")":
            depth -= 1

        if depth == 0 and ch.upper() == "L":
            slice_ = sql[i : i + 5].upper()
            if slice_ == "LIMIT":
                before = sql[i - 1] if i > 0 else " "
                after = sql[i + 5] if i + 5 < len(sql) else " "
                if (
                    not before.isalnum()
                    and before != "_"
                    and (after.isspace() or after.isdigit())
                ):
                    return True
        i += 1

    return False


def add_limit_if_missing(sql: str, limit: int = 10000) -> str:
    trimmed = sql.strip()
    kw = detect_statement_keyword(trimmed)
    if kw not in ("SELECT", "WITH"):
        return sql
    if _has_top_level_limit(trimmed):
        return sql
    return f"{trimmed} LIMIT {limit}"
