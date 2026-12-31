"""Read-only SQL validation strips a trailing semicolon even when followed by comments."""

import pytest

from atlas.integrations.sql_readonly import SqlDialect, validate_readonly_sql


@pytest.mark.parametrize(
    ("dialect", "sql", "expected"),
    [
        ("bigquery", "SELECT 1;", "SELECT 1"),
        ("bigquery", "SELECT 1  ;", "SELECT 1"),
        ("bigquery", "SELECT 1; -- note", "SELECT 1 -- note"),
        ("bigquery", "SELECT 1; /* note */", "SELECT 1 /* note */"),
        ("bigquery", "SELECT 1; # hash note", "SELECT 1 # hash note"),
        ("bigquery", "SELECT 'a;b'; -- keep inner", "SELECT 'a;b' -- keep inner"),
        ("snowflake", "SELECT 1; -- note", "SELECT 1 -- note"),
        ("snowflake", "SELECT 1; /* note */", "SELECT 1 /* note */"),
        ("snowflake", "SELECT 1; // slash note", "SELECT 1 // slash note"),
    ],
)
def test_validate_readonly_sql_strips_trailing_semicolon_before_trailing_comment(
    dialect: SqlDialect, sql: str, expected: str
) -> None:
    cleaned = validate_readonly_sql(sql, dialect=dialect, provider_name=dialect.title())
    assert cleaned == expected
    assert (
        validate_readonly_sql(cleaned, dialect=dialect, provider_name=dialect.title()) == expected
    )
