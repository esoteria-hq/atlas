"""Tests for the strictly read-only BigQuery connector using mocked httpx transport."""

import base64
import json
from typing import Any, cast
from urllib.parse import parse_qs

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from jsonschema import Draft202012Validator

from atlas.apps_data_connectors import (
    BIGQUERY_APP,
    BIGQUERY_DEFAULT_MAX_BYTES_BILLED,
    BIGQUERY_MAX_BYTES_BILLED_LIMIT,
    DATA_CONNECTOR_APPS,
)
from atlas.apps_entry import ApiRoute, KeyCheck
from atlas.integrations import api_apps, bigquery_api
from atlas.integrations.errors import ProviderError
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.tools.app_rules import capped, how_it_runs

pytestmark = pytest.mark.anyio

PROJECT_ID = "atlas-analytics-prod"
BEARER_TOKEN = "ya29.a0ARrdaM_example_bigquery_access_token_secret"
BASE_SETTINGS = {"project_id": PROJECT_ID, "location": "US"}


def _service_account_fixture() -> tuple[str, rsa.RSAPublicKey, str]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    payload = {
        "type": "service_account",
        "project_id": PROJECT_ID,
        "private_key_id": "key-id-98765",
        "private_key": pem,
        "client_email": "bq-reader@atlas-analytics-prod.iam.gserviceaccount.com",
        "client_id": "109876543210987654321",
        "token_uri": "https://oauth2.googleapis.com/token",
    }
    return json.dumps(payload), private_key.public_key(), pem


def _b64url_decode(segment: str) -> bytes:
    pad = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + pad)


def test_bigquery_app_and_catalogue_match_strict_readonly_contract() -> None:
    assert BIGQUERY_APP in DATA_CONNECTOR_APPS
    assert (BIGQUERY_APP.id, BIGQUERY_APP.name, BIGQUERY_APP.shelf, BIGQUERY_APP.connects_by) == (
        "bigquery",
        "BigQuery",
        "code",
        "key",
    )
    assert BIGQUERY_APP.may_change is None
    assert BIGQUERY_APP.only_listed is True
    assert BIGQUERY_APP.changes == ()
    assert BIGQUERY_APP.key_help is not None
    assert BIGQUERY_APP.key_check == KeyCheck("list_datasets")

    assert isinstance(BIGQUERY_APP.route, ApiRoute)
    assert BIGQUERY_APP.route.base == "https://bigquery.googleapis.com"
    assert BIGQUERY_APP.route.hosts == ("bigquery.googleapis.com",)
    assert BIGQUERY_APP.route.response_bytes == 2 * 1024 * 1024

    by_id = {setting.id: setting for setting in BIGQUERY_APP.settings}
    assert set(by_id) == {"project_id", "location", "max_bytes_billed"}
    assert by_id["project_id"].identity is True and by_id["project_id"].asked == "with_key"
    assert by_id["max_bytes_billed"].default == str(BIGQUERY_DEFAULT_MAX_BYTES_BILLED)

    expected_ops = {
        "list_datasets",
        "get_dataset",
        "list_tables",
        "get_table",
        "list_table_data",
        "query_readonly",
        "list_jobs",
        "get_job",
    }
    methods = api_apps.methods(BIGQUERY_APP)
    actions = api_apps.actions(BIGQUERY_APP)
    assert set(methods) == expected_ops
    assert set(BIGQUERY_APP.free) == expected_ops
    assert {action.id for action in actions} == expected_ops

    for op_id, method in methods.items():
        assert method.reads is True, op_id
        assert method.input_schema is not None, op_id
        assert method.input_schema.get("additionalProperties") is False, op_id
        cast(Any, Draft202012Validator).check_schema(method.input_schema)
        assert how_it_runs(BIGQUERY_APP, op_id) == "reads", op_id

    assert how_it_runs(BIGQUERY_APP, "delete_table") == "never"
    assert how_it_runs(BIGQUERY_APP, "insert_rows") == "never"

    action_by_id = {action.id: action for action in actions}
    assert capped(
        BIGQUERY_APP,
        "query_readonly",
        {"query": "SELECT 1", "max_results": 9999},
        action_by_id["query_readonly"].input_schema["properties"],
    ) == {"query": "SELECT 1", "max_results": 1000}


async def test_bigquery_dataset_and_table_operations_with_bearer() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/datasets":
            return httpx.Response(
                200,
                json={
                    "datasets": [{"datasetReference": {"datasetId": "finance"}, "location": "US"}]
                },
            )
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/datasets/finance":
            return httpx.Response(200, json={"id": f"{PROJECT_ID}:finance", "location": "US"})
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/datasets/finance/tables":
            return httpx.Response(
                200,
                json={"tables": [{"tableReference": {"tableId": "revenue"}, "type": "TABLE"}]},
            )
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/datasets/finance/tables/revenue":
            return httpx.Response(
                200,
                json={
                    "id": f"{PROJECT_ID}:finance.revenue",
                    "numRows": "42",
                    "schema": {"fields": [{"name": "month", "type": "STRING"}]},
                },
            )
        return httpx.Response(404, json={"error": {"message": f"unexpected {path}"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        r1 = await bigquery_api.send(
            http, BEARER_TOKEN, "list_datasets", {"max_results": 10}, BASE_SETTINGS
        )
        r2 = await bigquery_api.send(
            http, BEARER_TOKEN, "get_dataset", {"dataset_id": "finance"}, BASE_SETTINGS
        )
        r3 = await bigquery_api.send(
            http,
            BEARER_TOKEN,
            "list_tables",
            {"dataset_id": "finance", "max_results": 25},
            BASE_SETTINGS,
        )
        r4 = await bigquery_api.send(
            http,
            BEARER_TOKEN,
            "get_table",
            {"dataset_id": "finance", "table_id": "revenue", "view": "BASIC"},
            BASE_SETTINGS,
        )

    assert all(r.status_code == 200 for r in (r1, r2, r3, r4))
    assert r1.json()["datasets"][0]["datasetReference"]["datasetId"] == "finance"
    assert r2.json()["location"] == "US"
    assert r3.json()["tables"][0]["tableReference"]["tableId"] == "revenue"
    assert r4.json()["numRows"] == "42"
    for req in seen:
        assert req.url.host == "bigquery.googleapis.com"
        assert req.headers["authorization"] == f"Bearer {BEARER_TOKEN}"
    assert seen[0].url.params["maxResults"] == "10"
    assert seen[3].url.params["view"] == "BASIC"


async def test_bigquery_table_data_and_job_operations_with_bearer() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/datasets/finance/tables/revenue/data":
            return httpx.Response(200, json={"totalRows": "1", "rows": [{"f": [{"v": "2026-01"}]}]})
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/jobs":
            return httpx.Response(
                200, json={"jobs": [{"jobReference": {"jobId": "job-1"}, "state": "DONE"}]}
            )
        if path == f"/bigquery/v2/projects/{PROJECT_ID}/jobs/job-1":
            return httpx.Response(
                200, json={"jobReference": {"jobId": "job-1"}, "status": {"state": "DONE"}}
            )
        return httpx.Response(404, json={"error": {"message": f"unexpected {path}"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        r_data = await bigquery_api.send(
            http,
            BEARER_TOKEN,
            "list_table_data",
            {"dataset_id": "finance", "table_id": "revenue", "max_results": 5, "start_index": 0},
            BASE_SETTINGS,
        )
        r_jobs = await bigquery_api.send(
            http,
            BEARER_TOKEN,
            "list_jobs",
            {"state_filter": "done", "max_results": 15},
            BASE_SETTINGS,
        )
        r_job = await bigquery_api.send(
            http, BEARER_TOKEN, "get_job", {"job_id": "job-1"}, BASE_SETTINGS
        )

    assert all(r.status_code == 200 for r in (r_data, r_jobs, r_job))
    assert r_data.json()["totalRows"] == "1"
    assert r_jobs.json()["jobs"][0]["jobReference"]["jobId"] == "job-1"
    assert r_job.json()["status"]["state"] == "DONE"
    assert seen[0].url.params["maxResults"] == "5"
    assert seen[0].url.params["startIndex"] == "0"
    assert seen[1].url.params["stateFilter"] == "done"
    assert seen[2].url.params["location"] == "US"


async def test_bigquery_query_readonly_parses_rows_and_enforces_byte_cap_and_dry_run() -> None:
    captured_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == f"/bigquery/v2/projects/{PROJECT_ID}/queries"
        body = json.loads(request.content)
        captured_bodies.append(body)
        if body.get("dryRun"):
            return httpx.Response(
                200,
                json={
                    "jobComplete": True,
                    "totalBytesProcessed": "1048576",
                    "jobReference": {"jobId": "dry-run-1"},
                },
            )
        return httpx.Response(
            200,
            json={
                "jobComplete": True,
                "jobReference": {"jobId": "query-job-42", "location": "US"},
                "cacheHit": False,
                "totalRows": "2",
                "totalBytesProcessed": "2048",
                "totalBytesBilled": "10485760",
                "schema": {
                    "fields": [
                        {"name": "region", "type": "STRING"},
                        {"name": "arr_usd", "type": "FLOAT64"},
                    ]
                },
                "rows": [
                    {"f": [{"v": "NA"}, {"v": "125000.5"}]},
                    {"f": [{"v": "EU"}, {"v": None}]},
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        res = await bigquery_api.send(
            http,
            BEARER_TOKEN,
            "query_readonly",
            {"query": "SELECT region, arr_usd FROM finance.revenue LIMIT 2;"},
            BASE_SETTINGS,
        )
        dry = await bigquery_api.send(
            http,
            BEARER_TOKEN,
            "query_readonly",
            {
                "query": "WITH x AS (SELECT 1 AS a) SELECT a FROM x",
                "dry_run": True,
                "max_bytes_billed": 500_000_000,
                "location": "EU",
            },
            BASE_SETTINGS,
        )

    assert res.status_code == 200
    assert res.json() == {
        "job_id": "query-job-42",
        "job_complete": True,
        "dry_run": False,
        "cache_hit": False,
        "total_rows": 2,
        "total_bytes_processed": 2048,
        "total_bytes_billed": 10485760,
        "maximum_bytes_billed": BIGQUERY_DEFAULT_MAX_BYTES_BILLED,
        "columns": ["region", "arr_usd"],
        "rows": [
            {"region": "NA", "arr_usd": "125000.5"},
            {"region": "EU", "arr_usd": None},
        ],
        "count": 2,
    }
    assert captured_bodies[0]["useLegacySql"] is False
    assert captured_bodies[0]["maximumBytesBilled"] == str(BIGQUERY_DEFAULT_MAX_BYTES_BILLED)
    assert captured_bodies[0]["location"] == "US"
    assert captured_bodies[0]["dryRun"] is False

    assert dry.status_code == 200
    assert dry.json()["dry_run"] is True
    assert dry.json()["total_bytes_processed"] == 1048576
    assert captured_bodies[1]["dryRun"] is True
    assert captured_bodies[1]["maximumBytesBilled"] == "500000000"
    assert captured_bodies[1]["location"] == "EU"


async def test_bigquery_service_account_jwt_signing_and_token_exchange() -> None:
    sa_json, public_key, pem = _service_account_fixture()
    seen: list[httpx.Request] = []
    exchanged_token = "ya29.exchanged_service_account_token_value"

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if str(request.url) == "https://oauth2.googleapis.com/token":
            form = parse_qs(request.content.decode("utf-8"))
            assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
            assertion = form["assertion"][0]
            header_b64, claims_b64, sig_b64 = assertion.split(".")
            header = json.loads(_b64url_decode(header_b64))
            claims = json.loads(_b64url_decode(claims_b64))
            assert header == {"alg": "RS256", "typ": "JWT", "kid": "key-id-98765"}
            assert claims["iss"] == "bq-reader@atlas-analytics-prod.iam.gserviceaccount.com"
            assert claims["sub"] == claims["iss"]
            assert claims["aud"] == "https://oauth2.googleapis.com/token"
            assert claims["scope"] == "https://www.googleapis.com/auth/bigquery.readonly"
            assert 0 < claims["exp"] - claims["iat"] <= 3600
            signing_input = f"{header_b64}.{claims_b64}".encode("ascii")
            public_key.verify(
                _b64url_decode(sig_b64),
                signing_input,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
            return httpx.Response(
                200,
                json={"access_token": exchanged_token, "expires_in": 3600, "token_type": "Bearer"},
            )
        if request.url.host == "bigquery.googleapis.com":
            assert request.headers["authorization"] == f"Bearer {exchanged_token}"
            return httpx.Response(200, json={"datasets": []})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        account = await bigquery_api.check_key(BIGQUERY_APP, http, sa_json, BASE_SETTINGS, {})
        res = await bigquery_api.send(http, sa_json, "list_datasets", {}, BASE_SETTINGS)

    assert res.status_code == 200
    assert account == KeyAccount(
        key=f"{PROJECT_ID}:US",
        name=f"BigQuery ({PROJECT_ID})",
        address="bq-reader@atlas-analytics-prod.iam.gserviceaccount.com",
    )
    assert len(seen) == 3
    assert str(seen[0].url) == "https://oauth2.googleapis.com/token"
    assert pem not in res.text


async def test_bigquery_service_account_rejects_untrusted_token_uri_ssrf() -> None:
    sa_json, _, _ = _service_account_fixture()
    tampered = json.loads(sa_json)
    tampered["token_uri"] = "https://evil.example/steal-jwt"
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await bigquery_api.send(http, json.dumps(tampered), "list_datasets", {}, BASE_SETTINGS)
    assert exc.value.kind == "needs_reconnect"
    assert called is False


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "SELECT id, created_at, updated_at FROM `atlas-analytics-prod.finance.orders` LIMIT 10;",
        "WITH totals AS (SELECT region, SUM(amount) AS s FROM sales GROUP BY 1)"
        " SELECT * FROM totals",
        "SHOW TABLES",
        "DESCRIBE TABLE finance.revenue",
        "EXPLAIN SELECT * FROM finance.revenue",
        "#standardSQL\nSELECT 'DROP TABLE x; DELETE FROM y' AS label FROM t WHERE note = 'a;b'",
        'SELECT """INSERT INTO x""" AS sample, `update` FROM t',
    ],
)
def test_bigquery_sql_validator_accepts_safe_readonly_queries(sql: str) -> None:
    cleaned = bigquery_api.validate_readonly_sql(sql)
    assert cleaned and not cleaned.endswith(";")


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "   ",
        "INSERT INTO ds.t VALUES (1)",
        "UPDATE ds.t SET a = 1 WHERE TRUE",
        "DELETE FROM ds.t WHERE TRUE",
        "MERGE ds.t USING ds.s ON t.id = s.id WHEN MATCHED THEN DELETE",
        "CREATE TABLE ds.t (id INT64)",
        "DROP TABLE ds.t",
        "ALTER TABLE ds.t ADD COLUMN c STRING",
        "TRUNCATE TABLE ds.t",
        "GRANT `roles/bigquery.dataViewer` ON SCHEMA ds TO 'user:a@b.com'",
        "REVOKE `roles/bigquery.dataViewer` ON SCHEMA ds FROM 'user:a@b.com'",
        "CALL ds.my_proc()",
        "COPY ds.a ds.b",
        "PUT file://a @stage",
        "GET @stage file://a",
        "EXECUTE IMMEDIATE 'DROP TABLE ds.t'",
        "BEGIN SELECT 1; END",
        "EXPORT DATA OPTIONS(uri='gs://b/*.csv') AS SELECT 1",
        "SELECT 1; SELECT 2",
        "SELECT 1; DROP TABLE ds.t",
        "SELECT 1;;",
        "/* SELECT */ DROP TABLE ds.t",
        "-- SELECT 1\nDELETE FROM ds.t",
        "# SELECT 1\nINSERT INTO ds.t VALUES (1)",
        "WITH x AS (DELETE FROM ds.t RETURNING *) SELECT * FROM x",
        "EXPLAIN DROP TABLE ds.t",
        "SELECT 1 /* unclosed comment",
        "SELECT /* outer /* inner */ DROP TABLE ds.t */ 1",
        "SELECT 'unterminated string",
        "SELECT 1\x00",
    ],
)
async def test_bigquery_sql_validator_rejects_mutations_and_injection(bad_sql: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await bigquery_api.send(
                http, BEARER_TOKEN, "query_readonly", {"query": bad_sql}, BASE_SETTINGS
            )
    assert exc.value.kind == "not_allowed"
    assert called is False


@pytest.mark.parametrize(
    "bad_project",
    [
        "",
        "abc",
        "UpperCaseProj",
        "1starts-with-digit",
        "proj/../../etc",
        "proj?evil=1",
        "proj@evil.com",
        "a" * 31,
        "proj with space",
    ],
)
async def test_bigquery_rejects_invalid_project_id_ssrf(bad_project: str) -> None:
    called = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(ProviderError) as exc:
            await bigquery_api.send(
                http, BEARER_TOKEN, "list_datasets", {}, {"project_id": bad_project}
            )
    assert exc.value.kind == "needs_reconnect"
    assert called is False


async def test_bigquery_rejects_path_traversal_in_dataset_table_job_ids() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    ) as http:
        for action, args in (
            ("get_dataset", {"dataset_id": "../other"}),
            ("get_table", {"dataset_id": "ds", "table_id": "tbl/../../secret"}),
            ("get_job", {"job_id": "job?allUsers=true"}),
        ):
            with pytest.raises(ProviderError) as exc:
                await bigquery_api.send(http, BEARER_TOKEN, action, args, BASE_SETTINGS)
            assert exc.value.kind == "failed"


async def test_bigquery_enforces_maximum_bytes_billed_ceiling() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    ) as http:
        with pytest.raises(ProviderError, match="10 GiB"):
            await bigquery_api.send(
                http,
                BEARER_TOKEN,
                "query_readonly",
                {"query": "SELECT 1", "max_bytes_billed": BIGQUERY_MAX_BYTES_BILLED_LIMIT + 1},
                BASE_SETTINGS,
            )
        with pytest.raises(ProviderError, match="max_bytes_billed"):
            await bigquery_api.send(
                http,
                BEARER_TOKEN,
                "query_readonly",
                {"query": "SELECT 1"},
                {
                    "project_id": PROJECT_ID,
                    "max_bytes_billed": str(BIGQUERY_MAX_BYTES_BILLED_LIMIT + 1),
                },
            )


@pytest.mark.parametrize(
    ("upstream_status", "payload", "expected_status"),
    [
        (401, {"error": {"code": 401, "message": f"Invalid token {BEARER_TOKEN}"}}, 401),
        (403, {"error": {"code": 403, "message": "Access Denied: Dataset"}}, 403),
        (
            403,
            {
                "error": {
                    "code": 403,
                    "message": "Exceeded rate limits",
                    "errors": [{"reason": "rateLimitExceeded"}],
                }
            },
            429,
        ),
        (404, {"error": {"code": 404, "message": "Not found: Table"}}, 404),
        (429, {"error": {"code": 429, "message": "Too many requests"}}, 429),
    ],
)
async def test_bigquery_error_status_mapping_and_credential_redaction(
    upstream_status: int, payload: dict[str, Any], expected_status: int
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(upstream_status, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        response = await bigquery_api.send(http, BEARER_TOKEN, "list_datasets", {}, BASE_SETTINGS)

    assert response.status_code == expected_status
    assert BEARER_TOKEN not in response.text
    assert "error" in response.json()


async def test_bigquery_check_key_maps_failures_to_key_refused() -> None:
    for status, pattern in (
        (401, "credentials"),
        (403, "credentials"),
        (404, PROJECT_ID),
        (429, "busy"),
    ):
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r, s=status: httpx.Response(s, json={"error": {"message": "nope"}})
            )
        ) as http:
            with pytest.raises(KeyRefused, match=pattern):
                await bigquery_api.check_key(BIGQUERY_APP, http, BEARER_TOKEN, BASE_SETTINGS, {})


async def test_bigquery_truncates_oversized_response_at_2mb_and_strips_withheld_fields() -> None:
    big_rows = [{"f": [{"v": f"row-{i}-" + ("x" * 20_000)}]} for i in range(130)]

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobComplete": True,
                "schema": {"fields": [{"name": "blob", "type": "STRING"}]},
                "rows": big_rows,
                "private_key": "should-never-appear",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        response = await bigquery_api.send(
            http, BEARER_TOKEN, "query_readonly", {"query": "SELECT blob FROM ds.t"}, BASE_SETTINGS
        )

    assert response.status_code == 200
    assert len(response.content) <= 2 * 1024 * 1024
    body = response.json()
    assert body["truncated"] is True
    assert 0 < body["count"] == len(body["rows"]) < len(big_rows)
    assert "private_key" not in response.text


async def test_bigquery_refuses_unknown_or_mutating_action() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={}))
    ) as http:
        with pytest.raises(ProviderError) as exc:
            await bigquery_api.send(
                http, BEARER_TOKEN, "delete_dataset", {"dataset_id": "finance"}, BASE_SETTINGS
            )
    assert exc.value.kind == "not_allowed"
