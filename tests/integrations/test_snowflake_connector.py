"""Tests for the strictly read-only Snowflake SQL API v2 connector using mocked httpx."""

import json
from typing import Any, cast

import httpx
import pytest
from jsonschema import Draft202012Validator

from atlas.apps_data_connectors import DATA_CONNECTOR_APPS, SNOWFLAKE_APP
from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.integrations import api_apps, snowflake_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

ACCOUNT = "acme-analytics_prod"
PAT_TOKEN = "eyJraWQiOiJleGFtcGxlX3Nub3dmbGFrZV9wYXRfc2VjcmV0X3Rva2VuIn0"
BASE_SETTINGS = {
    "account": ACCOUNT,
    "warehouse": "COMPUTE_WH",
    "database": "FINANCE_DB",
    "schema": "PUBLIC",
    "role": "ANALYST_READONLY",
}


def _sf_rows_response(
    columns: list[str],
    rows: list[list[Any]],
    *,
    handle: str = "01b2c3d4-0000-1111-2222-333344445555",
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "statementHandle": handle,
            "code": "090001",
            "sqlState": "00000",
            "message": "Statement executed successfully.",
            "resultSetMetaData": {
                "numRows": len(rows),
                "format": "jsonv2",
                "rowType": [{"name": col, "type": "text"} for col in columns],
            },
            "data": rows,
        },
    )


def test_snowflake_app_and_catalogue_match_strict_readonly_contract() -> None:
    assert SNOWFLAKE_APP in DATA_CONNECTOR_APPS
    assert (
        SNOWFLAKE_APP.id,
        SNOWFLAKE_APP.name,
        SNOWFLAKE_APP.shelf,
        SNOWFLAKE_APP.connects_by,
    ) == ("snowflake", "Snowflake", "code", "key")
    assert SNOWFLAKE_APP.may_change is None
    assert SNOWFLAKE_APP.only_listed is True
    assert SNOWFLAKE_APP.changes == ()
    assert SNOWFLAKE_APP.key_help is not None
    assert SNOWFLAKE_APP.key_check == KeyCheck("check_connection")

    assert isinstance(SNOWFLAKE_APP.route, ApiRoute)
    assert SNOWFLAKE_APP.route.base == "https://snowflakecomputing.com"
    assert SNOWFLAKE_APP.route.hosts == ("snowflakecomputing.com",)
    assert SNOWFLAKE_APP.route.response_bytes == 2 * 1024 * 1024

    by_id = {setting.id: setting for setting in SNOWFLAKE_APP.settings}
    assert set(by_id) == {"account", "warehouse", "database", "schema", "role"}
    assert by_id["account"].identity is True and by_id["account"].asked == "with_key"

    expected_ops = {
        "check_connection",
        "list_databases",
        "list_schemas",
        "list_tables",
        "describe_table",
        "list_warehouses",
        "query_readonly",
    }
    methods = api_apps.methods(SNOWFLAKE_APP)
    actions = api_apps.actions(SNOWFLAKE_APP)
    assert set(methods) == expected_ops
    assert set(SNOWFLAKE_APP.free) == expected_ops
    assert {action.id for action in actions} == expected_ops

    for op_id, method in methods.items():
        assert method.reads is True, op_id
        assert method.input_schema is not None, op_id
        assert method.input_schema.get("additionalProperties") is False, op_id
        cast(Any, Draft202012Validator).check_schema(method.input_schema)
        assert how_it_runs(SNOWFLAKE_APP, op_id) == "reads", op_id

    assert how_it_runs(SNOWFLAKE_APP, "drop_table") == "never"
    assert how_it_runs(SNOWFLAKE_APP, "execute_dml") == "never"

    action_by_id = {action.id: action for action in actions}
    assert capped(
        SNOWFLAKE_APP,
        "query_readonly",
        {"sql": "SELECT 1", "max_rows": 5000},
        action_by_id["query_readonly"].input_schema["properties"],
    ) == {"sql": "SELECT 1", "max_rows": 1000}


async def test_snowflake_metadata_helper_operations_and_sql_api_v2_wire() -> None:
    seen: list[tuple[httpx.Request, dict[str, Any]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request, body))
        stmt = str(body["statement"])
        if stmt.startswith("SELECT CURRENT_USER()"):
            return _sf_rows_response(
                [
                    "CURRENT_USER",
                    "CURRENT_ROLE",
                    "CURRENT_WAREHOUSE",
                    "CURRENT_DATABASE",
                    "CURRENT_SCHEMA",
                    "CURRENT_ACCOUNT",
                ],
                [["ALICE", "ANALYST_READONLY", "COMPUTE_WH", "FINANCE_DB", "PUBLIC", "ACME123"]],
            )
        if stmt.startswith("SHOW DATABASES"):
            return _sf_rows_response(["name", "owner"], [["FINANCE_DB", "SYSADMIN"]])
        if stmt.startswith("SHOW SCHEMAS"):
            return _sf_rows_response(["name", "database_name"], [["PUBLIC", "FINANCE_DB"]])
        if stmt.startswith("SHOW TABLES"):
            return _sf_rows_response(["name", "kind"], [["REVENUE_MONTHLY", "TABLE"]])
        if stmt.startswith("DESCRIBE TABLE"):
            return _sf_rows_response(
                ["name", "type", "null?"],
                [["MONTH", "VARCHAR(16)", "N"], ["ARR_USD", "NUMBER(18,2)", "Y"]],
            )
        if stmt.startswith("SHOW WAREHOUSES"):
            return _sf_rows_response(["name", "state"], [["COMPUTE_WH", "STARTED"]])
        return httpx.Response(400, json={"message": f"unexpected statement: {stmt}"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        r_conn = await snowflake_api.send(http, PAT_TOKEN, "check_connection", {}, BASE_SETTINGS)
        r_dbs = await snowflake_api.send(
            http, PAT_TOKEN, "list_databases", {"limit": 20}, BASE_SETTINGS
        )
        r_sch = await snowflake_api.send(http, PAT_TOKEN, "list_schemas", {}, BASE_SETTINGS)
        r_tbl = await snowflake_api.send(http, PAT_TOKEN, "list_tables", {}, BASE_SETTINGS)
        r_desc = await snowflake_api.send(
            http, PAT_TOKEN, "describe_table", {"table": "REVENUE_MONTHLY"}, BASE_SETTINGS
        )
        r_wh = await snowflake_api.send(http, PAT_TOKEN, "list_warehouses", {}, BASE_SETTINGS)

    assert all(r.status_code == 200 for r in (r_conn, r_dbs, r_sch, r_tbl, r_desc, r_wh))
    assert r_conn.json()["current_user"] == "ALICE"
    assert r_conn.json()["current_role"] == "ANALYST_READONLY"
    assert r_dbs.json()["rows"] == [{"name": "FINANCE_DB", "owner": "SYSADMIN"}]
    assert r_sch.json()["rows"] == [{"name": "PUBLIC", "database_name": "FINANCE_DB"}]
    assert r_tbl.json()["rows"] == [{"name": "REVENUE_MONTHLY", "kind": "TABLE"}]
    assert r_desc.json()["rows"][0]["name"] == "MONTH"
    assert r_wh.json()["rows"] == [{"name": "COMPUTE_WH", "state": "STARTED"}]

    for req, body in seen:
        assert req.method == "POST"
        assert req.url == httpx.URL(f"https://{ACCOUNT}.snowflakecomputing.com/api/v2/statements")
        assert req.headers["authorization"] == f"Bearer {PAT_TOKEN}"
        assert body["warehouse"] == "COMPUTE_WH"
        assert body["database"] == "FINANCE_DB"
        assert body["schema"] == "PUBLIC"
        assert body["role"] == "ANALYST_READONLY"
        assert body["resultSetMetaData"] == {"format": "jsonv2"}

    assert seen[1][1]["statement"] == "SHOW DATABASES LIMIT 20"
    assert seen[2][1]["statement"] == 'SHOW SCHEMAS IN DATABASE "FINANCE_DB" LIMIT 100'
    assert seen[3][1]["statement"] == 'SHOW TABLES IN SCHEMA "FINANCE_DB"."PUBLIC" LIMIT 100'
    assert seen[4][1]["statement"] == 'DESCRIBE TABLE "FINANCE_DB"."PUBLIC"."REVENUE_MONTHLY"'
    assert seen[5][1]["statement"] == "SHOW WAREHOUSES LIMIT 100"


async def test_snowflake_query_readonly_respects_max_rows_and_overrides() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return _sf_rows_response(
            ["REGION", "ARR"],
            [["NA", "100"], ["EU", "200"], ["APAC", "300"]],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        res = await snowflake_api.send(
            http,
            PAT_TOKEN,
            "query_readonly",
            {
                "sql": "SELECT region, arr FROM revenue_monthly ORDER BY arr DESC;",
                "warehouse": "REPORTING_WH",
                "timeout_seconds": 45,
                "max_rows": 2,
            },
            BASE_SETTINGS,
        )

    assert res.status_code == 200
    body = res.json()
    assert body["columns"] == ["REGION", "ARR"]
    assert body["rows"] == [{"REGION": "NA", "ARR": "100"}, {"REGION": "EU", "ARR": "200"}]
    assert body["count"] == 2
    assert body["total_rows"] == 3
    assert body["truncated"] is True
    assert captured[0]["warehouse"] == "REPORTING_WH"
    assert captured[0]["timeout"] == 45
    assert captured[0]["statement"] == "SELECT region, arr FROM revenue_monthly ORDER BY arr DESC"


async def test_snowflake_handles_async_202_statement_status() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            202,
            json={
                "statementHandle": "async-handle-99",
                "message": "Asynchronous execution in progress.",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        res = await snowflake_api.send(
            http, PAT_TOKEN, "query_readonly", {"sql": "SELECT 1"}, BASE_SETTINGS
        )

    assert res.status_code == 200
    assert res.json() == {
        "status": "running",
        "statement_handle": "async-handle-99",
        "message": "Asynchronous execution in progress.",
        "rows": [],
        "count": 0,
    }


@pytest.mark.parametrize(
    "valid_account",
    [
        "orgname-account_name",
        "xy12345.us-east-1",
        "xy12345.us-east-1.aws",
        "AB12345.eu-central-1.azure",
    ],
)
def test_snowflake_account_validator_accepts_legitimate_identifiers(valid_account: str) -> None:
    assert snowflake_api.validate_account(valid_account) == valid_account.lower()


@pytest.mark.parametrize(
    "bad_account",
    [
        "",
        "a",
        "-leading-dash",
        "https://evil.com",
        "acct.snowflakecomputing.com/evil",
        "acct.snowflakecomputing.com",
        "acct@evil.com",
        "acct:8080",
        "acct?foo=bar",
        "acct#frag",
        "../etc/passwd",
        "acct..evil",
        "acct with space",
        "acct\r\nHost: evil.com",
    ],
)
async def test_snowflake_account_validator_blocks_ssrf(bad_account: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await snowflake_api.send(
                http, PAT_TOKEN, "check_connection", {}, {"account": bad_account}
            )
    assert exc.value.kind == "needs_reconnect"
    assert called is False


async def test_snowflake_rejects_sql_injection_in_identifiers() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    ) as http:
        with pytest.raises(ProviderError) as exc:
            await snowflake_api.send(
                http,
                PAT_TOKEN,
                "describe_table",
                {"table": 'ORDERS"; DROP TABLE ORDERS; --'},
                BASE_SETTINGS,
            )
        assert exc.value.kind == "failed"

        with pytest.raises(ProviderError) as exc2:
            await snowflake_api.send(
                http,
                PAT_TOKEN,
                "list_schemas",
                {},
                {"account": ACCOUNT, "database": "DB; DROP DATABASE FINANCE"},
            )
        assert exc2.value.kind == "needs_reconnect"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        'SELECT id, "update", created_at FROM finance_db.public.orders LIMIT 10;',
        "WITH cte AS (SELECT 1 AS n) SELECT * FROM cte",
        "SHOW TABLES IN SCHEMA finance_db.public",
        "DESCRIBE TABLE finance_db.public.orders",
        "EXPLAIN SELECT * FROM orders",
        "// line comment\n-- another comment\nSELECT 'DROP TABLE x; DELETE FROM y' AS msg",
        "SELECT $$INSERT INTO x; DROP TABLE y$$ AS raw_text",
    ],
)
def test_snowflake_sql_validator_accepts_safe_readonly_queries(sql: str) -> None:
    cleaned = snowflake_api.validate_readonly_sql(sql)
    assert cleaned and not cleaned.endswith(";")


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "   ",
        "INSERT INTO orders VALUES (1)",
        "UPDATE orders SET amount = 0",
        "DELETE FROM orders",
        "MERGE INTO orders USING stg ON orders.id = stg.id WHEN MATCHED THEN DELETE",
        "CREATE TABLE evil (id INT)",
        "DROP TABLE orders",
        "ALTER TABLE orders DROP COLUMN amount",
        "TRUNCATE TABLE orders",
        "GRANT ROLE ACCOUNTADMIN TO USER bob",
        "REVOKE SELECT ON TABLE orders FROM ROLE analyst",
        "CALL my_sp()",
        "COPY INTO @stage FROM orders",
        "PUT file:///tmp/a.csv @my_stage",
        "GET @my_stage file:///tmp/",
        "EXECUTE IMMEDIATE 'DROP TABLE orders'",
        "BEGIN SELECT 1; END",
        "EXPORT DATA AS SELECT 1",
        "SELECT 1; SELECT 2",
        "SELECT 1; DROP TABLE orders",
        "SELECT 1;;",
        "/* SELECT */ DROP TABLE orders",
        "-- SELECT 1\nDELETE FROM orders",
        "// SELECT 1\nUPDATE orders SET x=1",
        "WITH d AS (DELETE FROM orders) SELECT * FROM d",
        "EXPLAIN DROP TABLE orders",
        "SELECT 1 /* unclosed comment",
        "SELECT /* outer /* inner */ DROP TABLE orders */ 1",
        "SELECT $$unterminated dollar quote",
        "SELECT 'unterminated single quote",
        "SELECT 1\x00",
    ],
)
async def test_snowflake_sql_validator_rejects_mutations_and_injection(bad_sql: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await snowflake_api.send(
                http, PAT_TOKEN, "query_readonly", {"sql": bad_sql}, BASE_SETTINGS
            )
    assert exc.value.kind == "not_allowed"
    assert called is False


@pytest.mark.parametrize(
    ("upstream_status", "payload", "expected_status"),
    [
        (401, {"code": "390144", "message": f"JWT token {PAT_TOKEN} is invalid."}, 401),
        (403, {"code": "390201", "message": "Insufficient privileges to operate on table"}, 403),
        (404, {"code": "002003", "message": "Account or object does not exist"}, 404),
        (422, {"code": "001003", "message": "SQL compilation error: syntax error"}, 422),
        (429, {"code": "429001", "message": "Too many requests"}, 429),
    ],
)
async def test_snowflake_error_status_mapping_and_credential_redaction(
    upstream_status: int, payload: dict[str, Any], expected_status: int
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(upstream_status, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        response = await snowflake_api.send(http, PAT_TOKEN, "list_databases", {}, BASE_SETTINGS)

    assert response.status_code == expected_status
    assert PAT_TOKEN not in response.text
    assert "error" in response.json()


async def test_snowflake_check_key_returns_account_and_refuses_errors() -> None:
    def ok_handler(_request: httpx.Request) -> httpx.Response:
        return _sf_rows_response(
            [
                "CURRENT_USER",
                "CURRENT_ROLE",
                "CURRENT_WAREHOUSE",
                "CURRENT_DATABASE",
                "CURRENT_SCHEMA",
                "CURRENT_ACCOUNT",
            ],
            [["ALICE", "ANALYST_READONLY", "COMPUTE_WH", "FINANCE_DB", "PUBLIC", "ACME123"]],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as http:
        account = await snowflake_api.check_key(SNOWFLAKE_APP, http, PAT_TOKEN, BASE_SETTINGS, {})
    assert account == KeyAccount(
        key=f"{ACCOUNT}:ALICE",
        name=f"Snowflake ({ACCOUNT})",
        address="ALICE",
    )

    for status, pattern in (
        (401, "credentials"),
        (403, "credentials"),
        (404, ACCOUNT),
        (429, "busy"),
    ):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r, s=status: httpx.Response(s, json={"message": "refused"})
            )
        ) as http:
            with pytest.raises(KeyRefused, match=pattern):
                await snowflake_api.check_key(SNOWFLAKE_APP, http, PAT_TOKEN, BASE_SETTINGS, {})


async def test_snowflake_truncates_oversized_response_at_2mb_and_strips_withheld() -> None:
    big_rows = [[f"row-{i}-" + ("y" * 20_000)] for i in range(130)]

    def handler(_request: httpx.Request) -> httpx.Response:
        return _sf_rows_response(["BLOB"], big_rows)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        res = await snowflake_api.send(
            http,
            PAT_TOKEN,
            "query_readonly",
            {"sql": "SELECT blob FROM big_table", "max_rows": 500},
            BASE_SETTINGS,
        )

    assert res.status_code == 200
    assert len(res.content) <= 2 * 1024 * 1024
    body = res.json()
    assert body["truncated"] is True
    assert 0 < body["count"] == len(body["rows"]) < len(big_rows)


async def test_snowflake_refuses_unknown_or_mutating_action() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    ) as http:
        with pytest.raises(ProviderError) as exc:
            await snowflake_api.send(
                http, PAT_TOKEN, "drop_database", {"database": "FINANCE_DB"}, BASE_SETTINGS
            )
    assert exc.value.kind == "not_allowed"
