"""Strictly read-only Snowflake connector over Snowflake SQL API v2.

Authenticates with a Programmatic Access Token (PAT) or OAuth Bearer token against
`https://<account>.snowflakecomputing.com/api/v2/statements`, with strict SSRF-safe account
validation and read-only SQL enforcement.
"""

import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlsplit

import httpx

from atlas.apps_data_connectors import SNOWFLAKE_APP as SNOWFLAKE_APP
from atlas.apps_entry import App
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.sql_readonly import validate_readonly_sql as _validate_sql
from atlas.text_security import redact

type Json = dict[str, Any]
type _ActionHandler = Callable[["_StatementContext", Json], Awaitable[httpx.Response]]

__all__ = ["SNOWFLAKE_APP", "check_key", "send", "validate_account", "validate_readonly_sql"]

_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_RAW_STREAM_BYTES = 8 * 1024 * 1024
_DEFAULT_TIMEOUT_SECONDS = 30
_MAX_TIMEOUT_SECONDS = 120

_ACCOUNT = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,128}(\.[a-zA-Z0-9_-]{1,64})*$")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]{0,254}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_WITHHELD_FIELDS: frozenset[str] = frozenset(
    {"token", "access_token", "password", "private_key", "secret"}
)

_CHECK_CONNECTION_SQL = (
    "SELECT CURRENT_USER() AS current_user,"
    " CURRENT_ROLE() AS current_role,"
    " CURRENT_WAREHOUSE() AS current_warehouse,"
    " CURRENT_DATABASE() AS current_database,"
    " CURRENT_SCHEMA() AS current_schema,"
    " CURRENT_ACCOUNT() AS current_account"
)


@dataclass(frozen=True)
class _SnowflakeConfig:
    account: str
    warehouse: str | None
    database: str | None
    schema: str | None
    warehouse_role: str | None


@dataclass(frozen=True)
class _StatementContext:
    http: httpx.AsyncClient
    config: _SnowflakeConfig
    token: str


@dataclass(frozen=True)
class _StatementOptions:
    warehouse: str | None = None
    database: str | None = None
    schema: str | None = None
    warehouse_role: str | None = None
    timeout_seconds: int = _DEFAULT_TIMEOUT_SECONDS
    max_rows: int = 200


def validate_readonly_sql(sql: object) -> str:
    """Validate that `sql` is a single read-only Snowflake SQL query."""
    return _validate_sql(sql, dialect="snowflake", provider_name="Snowflake")


async def send(
    http: httpx.AsyncClient,
    token: str,
    action: str,
    arguments: dict[str, Any],
    settings: Mapping[str, str],
) -> httpx.Response:
    """Run one strictly read-only Snowflake operation over SQL API v2 and return JSON."""
    handler = _HANDLERS.get(action)
    if handler is None:
        raise ProviderError("not_allowed", f"This Snowflake operation is not supported: {action}.")

    config = _validated_config(settings)
    clean_token = _validated_token(token)
    ctx = _StatementContext(http=http, config=config, token=clean_token)
    return await handler(ctx, arguments)


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify Snowflake token and account reachability before storing the connection."""
    del app, secrets
    try:
        config = _validated_config(settings)
        response = await send(http, key, "check_connection", {}, settings)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error
    except httpx.HTTPError as error:
        raise KeyRefused("Snowflake didn't answer. Nothing was stored; try again.") from error

    if response.is_error:
        raise _key_check_refusal(response, config.account)

    body = _parse_check_connection_body(response)
    current_user = body.get("current_user")
    user_str = current_user.strip() if isinstance(current_user, str) else ""
    account_key = f"{config.account}:{user_str}" if user_str else config.account
    return KeyAccount(
        key=account_key,
        name=f"Snowflake ({config.account})",
        address=user_str,
    )


def _key_check_refusal(response: httpx.Response, account: str) -> KeyRefused:
    said = said_in(response).rstrip(".")
    because = f" ({said})" if said else ""
    if response.status_code in (401, 403):
        return KeyRefused(
            f"Snowflake didn't accept those credentials{because}. Check your Programmatic"
            " Access Token or OAuth token and role permissions, then try again."
        )
    if response.status_code == 404:
        return KeyRefused(
            f"Snowflake account '{account}' could not be reached{because}."
            " Check your account identifier and try again."
        )
    if response.status_code in (429, 503):
        return KeyRefused(f"Snowflake is busy right now{because}. Nothing was stored; try again.")
    return KeyRefused(
        f"Snowflake answered with an error ({response.status_code}){because}."
        " Nothing was stored; try again."
    )


def _parse_check_connection_body(response: httpx.Response) -> Json:
    try:
        parsed: object = response.json()
    except ValueError as error:
        raise KeyRefused("Snowflake returned an invalid connection response. Try again.") from error
    if not isinstance(parsed, dict):
        raise KeyRefused("Snowflake returned an invalid connection response. Try again.")
    return cast(Json, parsed)


def validate_account(raw: object) -> str:
    """Validate and normalize a Snowflake account identifier strictly against SSRF."""
    if not isinstance(raw, str):
        raise ProviderError(
            "needs_reconnect", "Connect Snowflake again with an account identifier."
        )
    account = raw.strip()
    lowered = account.lower()
    if (
        not account
        or len(account) > 190
        or lowered.endswith(".snowflakecomputing.com")
        or not _ACCOUNT.fullmatch(account)
    ):
        raise ProviderError(
            "needs_reconnect",
            "Connect Snowflake again with a valid account identifier (for example"
            " orgname-account_name or xy12345.us-east-1, without https:// or"
            " .snowflakecomputing.com).",
        )
    return lowered


def _validated_token(token: str) -> str:
    cleaned = token.strip()
    if not cleaned or _CONTROL_CHARS.search(cleaned) or any(ch.isspace() for ch in cleaned):
        raise ProviderError(
            "needs_reconnect",
            "Connect Snowflake again with a valid Programmatic Access Token or Bearer token.",
        )
    return cleaned


def _validated_optional_setting_ident(settings: Mapping[str, str], key: str) -> str | None:
    raw = settings.get(key, "").strip()
    if not raw:
        return None
    if not _IDENTIFIER.fullmatch(raw):
        raise ProviderError(
            "needs_reconnect", f"Connect Snowflake again with a valid {key} identifier."
        )
    return raw


def _validated_arg_ident(raw: object, label: str, *, required: bool = False) -> str | None:
    if raw is None or raw == "":
        if required:
            raise ProviderError("failed", f"Snowflake {label} is required.")
        return None
    if not isinstance(raw, str) or not _IDENTIFIER.fullmatch(raw.strip()):
        raise ProviderError("failed", f"Invalid Snowflake {label} identifier.")
    return raw.strip()


def _validated_config(settings: Mapping[str, str]) -> _SnowflakeConfig:
    return _SnowflakeConfig(
        account=validate_account(settings.get("account", "")),
        warehouse=_validated_optional_setting_ident(settings, "warehouse"),
        database=_validated_optional_setting_ident(settings, "database"),
        schema=_validated_optional_setting_ident(settings, "schema"),
        warehouse_role=_validated_optional_setting_ident(settings, "role"),
    )


def _statement_url(account: str) -> str:
    url = f"https://{account}.snowflakecomputing.com/api/v2/statements"
    parts = urlsplit(url)
    expected_host = f"{account}.snowflakecomputing.com"
    if (
        parts.scheme != "https"
        or parts.port is not None
        or parts.hostname != expected_host
        or parts.path != "/api/v2/statements"
        or parts.query
        or parts.fragment
    ):
        raise ProviderError("needs_reconnect", "Invalid Snowflake account endpoint.")
    return url


def _bounded_int(raw: object, default: int, minimum: int, maximum: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ProviderError("failed", "Expected an integer parameter.")
    if raw < minimum or raw > maximum:
        raise ProviderError("failed", f"Parameter must be between {minimum} and {maximum}.")
    return raw


def _statement_payload(
    config: _SnowflakeConfig, statement: str, options: _StatementOptions
) -> Json:
    payload: Json = {
        "statement": statement,
        "timeout": options.timeout_seconds,
        "resultSetMetaData": {"format": "jsonv2"},
    }
    optional_fields = (
        ("warehouse", options.warehouse or config.warehouse),
        ("database", options.database or config.database),
        ("schema", options.schema or config.schema),
        ("role", options.warehouse_role or config.warehouse_role),
    )
    for key, value in optional_fields:
        if value:
            payload[key] = value
    return payload


async def _execute_statement(
    ctx: _StatementContext, statement: str, options: _StatementOptions
) -> tuple[httpx.Response | None, Json]:
    url = _statement_url(ctx.config.account)
    payload = _statement_payload(ctx.config, statement, options)
    response = await api_responses.bounded_request(
        ctx.http,
        "POST",
        url,
        params=None,
        headers={
            "Authorization": f"Bearer {ctx.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "Atlas/1.0",
        },
        content=json.dumps(payload).encode("utf-8"),
        maximum=_MAX_RAW_STREAM_BYTES,
    )
    if response.is_error:
        return _error_response(response, (ctx.token,)), {}

    raw_data = _parse_json_object(response)
    if response.status_code == 202:
        return None, {
            "status": "running",
            "statement_handle": str(raw_data.get("statementHandle", "")),
            "message": str(raw_data.get("message", "Statement is still executing asynchronously.")),
            "rows": [],
            "count": 0,
        }

    formatted = _format_statement_result(raw_data, max_rows=options.max_rows)
    return None, cast(Json, _strip_withheld(formatted))


async def _statement_response(
    ctx: _StatementContext, statement: str, options: _StatementOptions
) -> httpx.Response:
    error_resp, result = await _execute_statement(ctx, statement, options)
    if error_resp is not None:
        return error_resp
    return httpx.Response(200, json=_bounded_payload(result, _MAX_RESPONSE_BYTES))


async def _check_connection(ctx: _StatementContext, _arguments: Json) -> httpx.Response:
    error_resp, result = await _execute_statement(
        ctx, _CHECK_CONNECTION_SQL, _StatementOptions(max_rows=1)
    )
    if error_resp is not None:
        return error_resp
    first_row: Json = {}
    rows = result.get("rows")
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        first_row = {str(k).lower(): v for k, v in cast(Json, rows[0]).items()}
    return httpx.Response(
        200,
        json={
            "account": ctx.config.account,
            "statement_handle": result.get("statement_handle", ""),
            "current_user": first_row.get("current_user"),
            "current_role": first_row.get("current_role"),
            "current_warehouse": first_row.get("current_warehouse"),
            "current_database": first_row.get("current_database"),
            "current_schema": first_row.get("current_schema"),
            "current_account": first_row.get("current_account"),
        },
    )


async def _list_databases(ctx: _StatementContext, arguments: Json) -> httpx.Response:
    limit = _bounded_int(arguments.get("limit"), 100, 1, 1000)
    return await _statement_response(
        ctx, f"SHOW DATABASES LIMIT {limit}", _StatementOptions(max_rows=limit)
    )


async def _list_schemas(ctx: _StatementContext, arguments: Json) -> httpx.Response:
    limit = _bounded_int(arguments.get("limit"), 100, 1, 1000)
    database = _validated_arg_ident(arguments.get("database"), "database") or ctx.config.database
    sql = (
        f'SHOW SCHEMAS IN DATABASE "{database}" LIMIT {limit}'
        if database
        else f"SHOW SCHEMAS LIMIT {limit}"
    )
    return await _statement_response(ctx, sql, _StatementOptions(database=database, max_rows=limit))


async def _list_tables(ctx: _StatementContext, arguments: Json) -> httpx.Response:
    limit = _bounded_int(arguments.get("limit"), 100, 1, 1000)
    database = _validated_arg_ident(arguments.get("database"), "database") or ctx.config.database
    schema = _validated_arg_ident(arguments.get("schema"), "schema") or ctx.config.schema
    if database and schema:
        sql = f'SHOW TABLES IN SCHEMA "{database}"."{schema}" LIMIT {limit}'
    elif schema:
        sql = f'SHOW TABLES IN SCHEMA "{schema}" LIMIT {limit}'
    elif database:
        sql = f'SHOW TABLES IN DATABASE "{database}" LIMIT {limit}'
    else:
        sql = f"SHOW TABLES LIMIT {limit}"
    return await _statement_response(
        ctx, sql, _StatementOptions(database=database, schema=schema, max_rows=limit)
    )


async def _describe_table(ctx: _StatementContext, arguments: Json) -> httpx.Response:
    table = _validated_arg_ident(arguments.get("table"), "table", required=True)
    assert table is not None
    database = _validated_arg_ident(arguments.get("database"), "database") or ctx.config.database
    schema = _validated_arg_ident(arguments.get("schema"), "schema") or ctx.config.schema
    if database and schema:
        qualified = f'"{database}"."{schema}"."{table}"'
    elif schema:
        qualified = f'"{schema}"."{table}"'
    else:
        qualified = f'"{table}"'
    return await _statement_response(
        ctx,
        f"DESCRIBE TABLE {qualified}",
        _StatementOptions(database=database, schema=schema, max_rows=1000),
    )


async def _list_warehouses(ctx: _StatementContext, arguments: Json) -> httpx.Response:
    limit = _bounded_int(arguments.get("limit"), 100, 1, 1000)
    return await _statement_response(
        ctx, f"SHOW WAREHOUSES LIMIT {limit}", _StatementOptions(max_rows=limit)
    )


async def _query_readonly(ctx: _StatementContext, arguments: Json) -> httpx.Response:
    sql = validate_readonly_sql(arguments.get("sql", ""))
    options = _StatementOptions(
        warehouse=_validated_arg_ident(arguments.get("warehouse"), "warehouse"),
        database=_validated_arg_ident(arguments.get("database"), "database"),
        schema=_validated_arg_ident(arguments.get("schema"), "schema"),
        warehouse_role=_validated_arg_ident(arguments.get("role"), "role"),
        timeout_seconds=_bounded_int(
            arguments.get("timeout_seconds"), _DEFAULT_TIMEOUT_SECONDS, 1, _MAX_TIMEOUT_SECONDS
        ),
        max_rows=_bounded_int(arguments.get("max_rows"), 200, 1, 1000),
    )
    return await _statement_response(ctx, sql, options)


_HANDLERS: dict[str, _ActionHandler] = {
    "check_connection": _check_connection,
    "list_databases": _list_databases,
    "list_schemas": _list_schemas,
    "list_tables": _list_tables,
    "describe_table": _describe_table,
    "list_warehouses": _list_warehouses,
    "query_readonly": _query_readonly,
}


def _parse_json_object(response: httpx.Response) -> Json:
    if not response.content:
        return {}
    try:
        parsed: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", "Snowflake returned invalid JSON.") from error
    if not isinstance(parsed, dict):
        raise ProviderError("failed", "Snowflake returned an unexpected non-object response.")
    return cast(Json, parsed)


def _extract_columns(meta: Json) -> list[str]:
    row_type = meta.get("rowType")
    if not isinstance(row_type, list):
        return []
    columns: list[str] = []
    seen_counts: dict[str, int] = {}
    for idx, col in enumerate(cast(list[object], row_type)):
        raw_name = (
            str(cast(Json, col).get("name", f"col_{idx}"))
            if isinstance(col, dict)
            else f"col_{idx}"
        )
        count = seen_counts.get(raw_name, 0) + 1
        seen_counts[raw_name] = count
        columns.append(raw_name if count == 1 else f"{raw_name}_{count}")
    return columns


def _extract_rows(raw_rows: object, columns: list[str], max_rows: int) -> tuple[list[Json], bool]:
    if not isinstance(raw_rows, list):
        return [], False
    all_rows = cast(list[object], raw_rows)
    truncated = len(all_rows) > max_rows
    parsed_rows: list[Json] = []
    for row_item in all_rows[:max_rows]:
        if not isinstance(row_item, list):
            continue
        row_dict: Json = {}
        for idx, val in enumerate(cast(list[object], row_item)):
            col_name = columns[idx] if idx < len(columns) else f"col_{idx}"
            row_dict[col_name] = val
        parsed_rows.append(row_dict)
    return parsed_rows, truncated


def _format_statement_result(data: Json, *, max_rows: int) -> Json:
    meta = (
        cast(Json, data.get("resultSetMetaData") or {})
        if isinstance(data.get("resultSetMetaData"), dict)
        else {}
    )
    columns = _extract_columns(meta)
    parsed_rows, truncated = _extract_rows(data.get("data"), columns, max_rows)
    num_rows_raw = meta.get("numRows")
    total_rows = (
        num_rows_raw
        if isinstance(num_rows_raw, int) and not isinstance(num_rows_raw, bool)
        else len(parsed_rows)
    )
    result: Json = {
        "statement_handle": str(data.get("statementHandle", "")),
        "columns": columns,
        "rows": parsed_rows,
        "count": len(parsed_rows),
        "total_rows": total_rows,
    }
    if truncated or total_rows > len(parsed_rows):
        result["truncated"] = True
    return result


def _error_response(response: httpx.Response, secret_values: tuple[str, ...]) -> httpx.Response:
    raw_code = f"HTTP_{response.status_code}"
    try:
        parsed: object = response.json()
        if isinstance(parsed, dict) and (code_val := cast(Json, parsed).get("code")):
            raw_code = str(code_val)
    except ValueError:
        pass
    raw_message = said_in(response) or f"Snowflake returned HTTP {response.status_code}."
    return httpx.Response(
        response.status_code,
        json={"error": {"code": raw_code, "message": _scrub(raw_message, secret_values)}},
    )


def _strip_withheld(value: object) -> object:
    if isinstance(value, dict):
        return {
            str(k): _strip_withheld(v)
            for k, v in cast(Json, value).items()
            if str(k) not in _WITHHELD_FIELDS
        }
    if isinstance(value, list):
        return [_strip_withheld(item) for item in cast(list[object], value)]
    return value


def _encoded_size(payload: Json) -> int:
    return len(json.dumps(payload, separators=(",", ":")).encode("utf-8"))


def _bounded_payload(payload: Json, limit: int) -> Json:
    if _encoded_size(payload) <= limit:
        return payload
    items = payload.get("rows")
    if isinstance(items, list) and items:
        rows = cast(list[object], items)
        low, high = 0, len(rows)
        while low < high:
            mid = (low + high + 1) // 2
            candidate = {**payload, "rows": rows[:mid], "count": mid, "truncated": True}
            if _encoded_size(candidate) <= limit:
                low = mid
            else:
                high = mid - 1
        trimmed = {**payload, "rows": rows[:low], "count": low, "truncated": True}
        if _encoded_size(trimmed) <= limit:
            return trimmed
    raise ProviderError(
        "failed",
        "Snowflake returned more data than Atlas's 2 MiB response limit."
        " Add a tighter LIMIT or SELECT fewer columns.",
    )


def _scrub(text: str, secret_values: tuple[str, ...]) -> str:
    cleaned = text
    for secret in secret_values:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return redact(cleaned)
