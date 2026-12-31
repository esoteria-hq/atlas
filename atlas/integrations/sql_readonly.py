"""Dialect-aware read-only SQL lexer and validator for BigQuery and Snowflake connectors."""

from typing import Literal

from atlas.integrations.errors import ProviderError

type SqlDialect = Literal["bigquery", "snowflake"]

_MAX_SQL_CHARS = 50_000
_ALLOWED_SQL_STARTERS: frozenset[str] = frozenset({"SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN"})
_FORBIDDEN_SQL_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "MERGE",
        "CREATE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "GRANT",
        "REVOKE",
        "CALL",
        "COPY",
        "PUT",
        "GET",
        "EXECUTE",
        "BEGIN",
        "EXPORT",
    }
)


def validate_readonly_sql(sql: object, *, dialect: SqlDialect, provider_name: str) -> str:
    """Validate that `sql` is a single read-only query; return trimmed SQL without trailing `;`."""
    stripped = _check_raw_sql(sql, provider_name)
    tokens, semi_positions = _tokenize(stripped, dialect, provider_name)
    meaningful, trailing_semi_pos = _check_single_statement(tokens, semi_positions, provider_name)
    _check_readonly_keywords(meaningful, provider_name)
    if trailing_semi_pos is not None:
        return (stripped[:trailing_semi_pos] + stripped[trailing_semi_pos + 1 :]).rstrip()
    return stripped


def _check_raw_sql(sql: object, provider: str) -> str:
    if not isinstance(sql, str):
        raise ProviderError("not_allowed", f"{provider} query must be a non-empty SQL string.")
    if "\x00" in sql:
        raise ProviderError("not_allowed", f"{provider} query must not contain NUL bytes.")
    stripped = sql.strip()
    if not stripped:
        raise ProviderError("not_allowed", f"{provider} query cannot be empty.")
    if len(stripped) > _MAX_SQL_CHARS:
        raise ProviderError(
            "not_allowed", f"{provider} query exceeds the {_MAX_SQL_CHARS}-character limit."
        )
    return stripped


def _check_single_statement(
    tokens: list[tuple[str, str]], semi_positions: list[int], provider: str
) -> tuple[list[tuple[str, str]], int | None]:
    if not tokens:
        raise ProviderError(
            "not_allowed", f"{provider} query contains no executable SQL statement."
        )
    semis = [idx for idx, (kind, _) in enumerate(tokens) if kind == "semicolon"]
    if len(semis) > 1 or (len(semis) == 1 and semis[0] != len(tokens) - 1):
        raise ProviderError(
            "not_allowed",
            "Only a single read-only SQL statement is allowed; multi-statement SQL is blocked.",
        )
    meaningful = tokens[:-1] if semis else tokens
    if not meaningful:
        raise ProviderError(
            "not_allowed", f"{provider} query contains no executable SQL statement."
        )
    return meaningful, (semi_positions[0] if semis else None)


def _check_readonly_keywords(tokens: list[tuple[str, str]], provider: str) -> None:
    first_kind, first_value = tokens[0]
    if first_kind != "word" or first_value not in _ALLOWED_SQL_STARTERS:
        raise ProviderError(
            "not_allowed",
            f"{provider} connector is strictly read-only and only allows SELECT, WITH, SHOW,"
            " DESCRIBE, or EXPLAIN queries.",
        )
    for kind, value in tokens:
        if kind == "word" and value in _FORBIDDEN_SQL_KEYWORDS:
            raise ProviderError(
                "not_allowed",
                f"{provider} connector is strictly read-only; keyword '{value}' is not allowed.",
            )


def _tokenize(
    sql: str, dialect: SqlDialect, provider: str
) -> tuple[list[tuple[str, str]], list[int]]:
    tokens: list[tuple[str, str]] = []
    semi_positions: list[int] = []
    n = len(sql)
    i = 0
    while i < n:
        ch = sql[i]
        if ch.isspace():
            i += 1
            continue
        comment_end = _scan_comment(sql, i, dialect, provider)
        if comment_end is not None:
            i = comment_end
            continue
        quoted = _scan_quoted_token(sql, i, dialect, provider)
        if quoted is not None:
            token, i = quoted
            tokens.append(token)
            continue
        if ch == ";":
            tokens.append(("semicolon", ";"))
            semi_positions.append(i)
            i += 1
            continue
        if ch.isalpha() or ch == "_":
            token, i = _scan_word_or_prefixed_string(sql, i, dialect, provider)
            tokens.append(token)
            continue
        tokens.append(("other", ch))
        i += 1
    return tokens, semi_positions


def _scan_comment(sql: str, pos: int, dialect: SqlDialect, provider: str) -> int | None:
    pair = sql[pos : pos + 2]
    is_line_comment = (
        pair == "--"
        or (dialect == "bigquery" and sql[pos] == "#")
        or (dialect == "snowflake" and pair == "//")
    )
    if is_line_comment:
        newline = sql.find("\n", pos)
        return len(sql) if newline == -1 else newline + 1
    if pair == "/*":
        end = sql.find("*/", pos + 2)
        if end == -1:
            raise ProviderError("not_allowed", f"{provider} query has an unclosed block comment.")
        if "/*" in sql[pos + 2 : end]:
            raise ProviderError(
                "not_allowed", f"Nested block comments are not allowed in {provider} queries."
            )
        return end + 2
    return None


def _scan_quoted_token(
    sql: str, pos: int, dialect: SqlDialect, provider: str
) -> tuple[tuple[str, str], int] | None:
    ch = sql[pos]
    if dialect == "bigquery" and sql[pos : pos + 3] in ("'''", '"""'):
        end = _consume_triple_quoted(sql, pos + 3, sql[pos : pos + 3], provider)
        return ("literal", ""), end
    if dialect == "snowflake" and sql[pos : pos + 2] == "$$":
        end = sql.find("$$", pos + 2)
        if end == -1:
            raise ProviderError(
                "not_allowed", f"{provider} query has an unterminated $$ string literal."
            )
        return ("literal", ""), end + 2
    if ch == "'":
        end = _consume_quoted(sql, pos + 1, "'", allow_backslash=True, provider=provider)
        return ("literal", ""), end
    if ch == '"':
        kind = "literal" if dialect == "bigquery" else "ident"
        end = _consume_quoted(
            sql, pos + 1, '"', allow_backslash=(dialect == "bigquery"), provider=provider
        )
        return (kind, ""), end
    if dialect == "bigquery" and ch == "`":
        end = _consume_quoted(sql, pos + 1, "`", allow_backslash=True, provider=provider)
        return ("ident", ""), end
    return None


def _scan_word_or_prefixed_string(
    sql: str, pos: int, dialect: SqlDialect, provider: str
) -> tuple[tuple[str, str], int]:
    n = len(sql)
    i = pos
    while i < n and (sql[i].isalnum() or sql[i] in ("_", "$")):
        i += 1
    upper = sql[pos:i].upper()
    if dialect == "bigquery" and upper in ("R", "B", "RB", "BR") and i < n and sql[i] in ("'", '"'):
        if sql[i : i + 3] in ("'''", '"""'):
            end = _consume_triple_quoted(sql, i + 3, sql[i : i + 3], provider)
        else:
            end = _consume_quoted(
                sql, i + 1, sql[i], allow_backslash="R" not in upper, provider=provider
            )
        return ("literal", ""), end
    return ("word", upper), i


def _consume_triple_quoted(sql: str, start: int, quote_seq: str, provider: str) -> int:
    n = len(sql)
    i = start
    while i < n:
        if sql[i] == "\\":
            i += 2
            continue
        if sql[i : i + 3] == quote_seq:
            return i + 3
        i += 1
    raise ProviderError("not_allowed", f"{provider} query has an unterminated string literal.")


def _consume_quoted(
    sql: str, start: int, quote_char: str, *, allow_backslash: bool, provider: str
) -> int:
    n = len(sql)
    i = start
    while i < n:
        ch = sql[i]
        if allow_backslash and ch == "\\":
            i += 2
            continue
        if ch == quote_char:
            if i + 1 < n and sql[i + 1] == quote_char:
                i += 2
                continue
            return i + 1
        i += 1
    raise ProviderError("not_allowed", f"{provider} query has an unterminated quoted token.")
