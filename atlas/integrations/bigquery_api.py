"""Strictly read-only Google BigQuery connector over BigQuery REST API v2.

Supports either a Google OAuth Bearer access token or a pasted Google Service Account JSON key
(signing a short-lived RS256 JWT with `cryptography` and exchanging it at
`https://oauth2.googleapis.com/token` with the `bigquery.readonly` scope).
"""

import base64
import hashlib
import json
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote
from weakref import WeakKeyDictionary

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from atlas.apps_data_connectors import (
    BIGQUERY_APP as BIGQUERY_APP,
)
from atlas.apps_data_connectors import (
    BIGQUERY_DEFAULT_MAX_BYTES_BILLED,
    BIGQUERY_MAX_BYTES_BILLED_LIMIT,
)
from atlas.apps_entry import App
from atlas.integrations import api_responses
from atlas.integrations.errors import ProviderError, reasons, said_in
from atlas.integrations.keys import KeyAccount, KeyRefused
from atlas.integrations.sql_readonly import validate_readonly_sql as _validate_sql
from atlas.text_security import redact

type Json = dict[str, Any]
type _ActionHandler = Callable[["_CallContext", Json], Awaitable[httpx.Response]]

__all__ = ["BIGQUERY_APP", "check_key", "send", "validate_readonly_sql"]

_API_BASE = "https://bigquery.googleapis.com/bigquery/v2"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_READONLY_SCOPE = "https://www.googleapis.com/auth/bigquery.readonly"
_JWT_TTL_SECONDS = 600
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_RAW_STREAM_BYTES = 8 * 1024 * 1024

_PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,29}$")
_DATASET_ID = re.compile(r"^[A-Za-z0-9_]{1,1024}$")
_TABLE_ID = re.compile(r"^[A-Za-z0-9_$-]{1,1024}$")
_JOB_ID = re.compile(r"^[A-Za-z0-9_-]{1,1024}$")
_LOCATION = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_WITHHELD_FIELDS: frozenset[str] = frozenset(
    {
        "private_key",
        "private_key_id",
        "access_token",
        "client_secret",
        "refresh_token",
        "token",
    }
)
_TRUNCATION_KEYS: tuple[str, ...] = ("rows", "datasets", "tables", "jobs")

_TOKEN_CACHE: WeakKeyDictionary[httpx.AsyncClient, dict[str, tuple[float, str]]] = (
    WeakKeyDictionary()
)


@dataclass(frozen=True)
class _ServiceAccount:
    client_email: str
    private_key: str
    private_key_id: str | None


@dataclass(frozen=True)
class _BigQueryConfig:
    project_id: str
    location: str | None
    max_bytes_billed: int


@dataclass(frozen=True)
class _CallContext:
    http: httpx.AsyncClient
    config: _BigQueryConfig
    token: str
    secret_values: tuple[str, ...]


def validate_readonly_sql(sql: object) -> str:
    """Validate that `sql` is a single read-only BigQuery Standard SQL query."""
    return _validate_sql(sql, dialect="bigquery", provider_name="BigQuery")


async def send(
    http: httpx.AsyncClient,
    credential: str,
    action: str,
    arguments: dict[str, Any],
    settings: Mapping[str, str],
) -> httpx.Response:
    """Run one strictly read-only BigQuery operation and return a bounded JSON response."""
    handler = _HANDLERS.get(action)
    if handler is None:
        raise ProviderError("not_allowed", f"This BigQuery operation is not supported: {action}.")

    config = _validated_config(settings)
    access_token, secret_values = await _resolve_access_token(http, credential)
    ctx = _CallContext(http=http, config=config, token=access_token, secret_values=secret_values)
    return await handler(ctx, arguments)


async def check_key(
    app: App,
    http: httpx.AsyncClient,
    key: str,
    settings: Mapping[str, str],
    secrets: Mapping[str, str] | None = None,
) -> KeyAccount:
    """Verify BigQuery credentials and project access with list_datasets before storing."""
    del app, secrets
    config = _validated_config_for_check(settings)
    client_email = _extract_service_account_email(key)
    try:
        response = await send(http, key, "list_datasets", {"max_results": 1}, settings)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error
    except httpx.HTTPError as error:
        raise KeyRefused("BigQuery didn't answer. Nothing was stored; try again.") from error

    if response.is_error:
        raise _key_check_refusal(response, config.project_id)

    account_key = f"{config.project_id}:{config.location}" if config.location else config.project_id
    return KeyAccount(
        key=account_key,
        name=f"BigQuery ({config.project_id})",
        address=client_email,
    )


def _key_check_refusal(response: httpx.Response, project_id: str) -> KeyRefused:
    said = said_in(response).rstrip(".")
    because = f" ({said})" if said else ""
    if response.status_code in (401, 403):
        return KeyRefused(
            f"BigQuery didn't accept those credentials{because}. Check your token or"
            " Service Account JSON key and BigQuery permissions, then try again."
        )
    if response.status_code == 404:
        return KeyRefused(
            f"BigQuery could not find project '{project_id}'{because}."
            " Check your GCP Project ID and try again."
        )
    if response.status_code in (429, 503):
        return KeyRefused(f"BigQuery is busy right now{because}. Nothing was stored; try again.")
    return KeyRefused(
        f"BigQuery answered with an error ({response.status_code}){because}."
        " Nothing was stored; try again."
    )


def _validated_config(settings: Mapping[str, str]) -> _BigQueryConfig:
    project_id = settings.get("project_id", "").strip()
    if not _PROJECT_ID.fullmatch(project_id):
        raise ProviderError(
            "needs_reconnect",
            "Connect BigQuery again with a valid GCP Project ID (5-30 lowercase letters,"
            " digits, or hyphens, starting with a letter).",
        )
    location = settings.get("location", "").strip() or None
    if location is not None and not _LOCATION.fullmatch(location):
        raise ProviderError(
            "needs_reconnect",
            "Connect BigQuery again with a valid location (letters, digits, hyphens, underscores).",
        )
    max_bytes = _parse_configured_bytes_cap(settings.get("max_bytes_billed", "").strip())
    return _BigQueryConfig(project_id=project_id, location=location, max_bytes_billed=max_bytes)


def _parse_configured_bytes_cap(raw_cap: str) -> int:
    if not raw_cap:
        return BIGQUERY_DEFAULT_MAX_BYTES_BILLED
    try:
        max_bytes = int(raw_cap)
    except ValueError as error:
        raise ProviderError(
            "needs_reconnect",
            "Connect BigQuery again with a numeric max_bytes_billed setting.",
        ) from error
    if max_bytes < 1 or max_bytes > BIGQUERY_MAX_BYTES_BILLED_LIMIT:
        raise ProviderError(
            "needs_reconnect",
            f"max_bytes_billed must be between 1 and {BIGQUERY_MAX_BYTES_BILLED_LIMIT} bytes"
            " (10 GiB).",
        )
    return max_bytes


def _validated_config_for_check(settings: Mapping[str, str]) -> _BigQueryConfig:
    try:
        return _validated_config(settings)
    except ProviderError as error:
        raise KeyRefused(str(error)) from error


def _extract_service_account_email(credential: str) -> str:
    cleaned = credential.strip()
    if not cleaned.startswith("{"):
        return ""
    try:
        parsed: object = json.loads(cleaned)
    except ValueError:
        return ""
    if not isinstance(parsed, dict):
        return ""
    email = cast(Json, parsed).get("client_email")
    return email.strip() if isinstance(email, str) else ""


def _parse_service_account(credential: str) -> _ServiceAccount:
    data = _load_sa_json_object(credential)
    if data.get("type") != "service_account":
        raise ProviderError(
            "needs_reconnect", "BigQuery JSON credentials must have type='service_account'."
        )
    token_uri = data.get("token_uri")
    if token_uri is not None and token_uri != _GOOGLE_TOKEN_URL:
        raise ProviderError(
            "needs_reconnect", f"BigQuery Service Account token_uri must be {_GOOGLE_TOKEN_URL}."
        )
    client_email = data.get("client_email")
    private_key = data.get("private_key")
    if (
        not isinstance(client_email, str)
        or not client_email.strip()
        or _CONTROL_CHARS.search(client_email)
    ):
        raise ProviderError(
            "needs_reconnect", "BigQuery Service Account JSON is missing a valid client_email."
        )
    if not isinstance(private_key, str) or "PRIVATE KEY" not in private_key:
        raise ProviderError(
            "needs_reconnect", "BigQuery Service Account JSON is missing a valid PEM private_key."
        )
    raw_kid = data.get("private_key_id")
    kid = raw_kid.strip() if isinstance(raw_kid, str) and raw_kid.strip() else None
    return _ServiceAccount(
        client_email=client_email.strip(), private_key=private_key, private_key_id=kid
    )


def _load_sa_json_object(credential: str) -> Json:
    try:
        parsed: object = json.loads(credential)
    except ValueError as error:
        raise ProviderError(
            "needs_reconnect",
            "BigQuery Service Account JSON key is not valid JSON. Paste the full JSON key or an"
            " OAuth access token.",
        ) from error
    if not isinstance(parsed, dict):
        raise ProviderError(
            "needs_reconnect", "BigQuery Service Account JSON key must be a JSON object."
        )
    return cast(Json, parsed)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _sign_service_account_jwt(sa: _ServiceAccount, now: int) -> str:
    try:
        loaded_key = serialization.load_pem_private_key(
            sa.private_key.encode("utf-8"), password=None
        )
    except (ValueError, TypeError) as error:
        raise ProviderError(
            "needs_reconnect", "BigQuery Service Account private_key could not be parsed."
        ) from error
    if not isinstance(loaded_key, rsa.RSAPrivateKey):
        raise ProviderError(
            "needs_reconnect", "BigQuery Service Account private_key must be an RSA key."
        )

    header: Json = {"alg": "RS256", "typ": "JWT"}
    if sa.private_key_id:
        header["kid"] = sa.private_key_id
    claims: Json = {
        "iss": sa.client_email,
        "sub": sa.client_email,
        "scope": _READONLY_SCOPE,
        "aud": _GOOGLE_TOKEN_URL,
        "iat": now,
        "exp": now + _JWT_TTL_SECONDS,
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    )
    signature = loaded_key.sign(signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(signature)}"


async def _resolve_access_token(
    http: httpx.AsyncClient, credential: str
) -> tuple[str, tuple[str, ...]]:
    cleaned = credential.strip()
    if not cleaned:
        raise ProviderError(
            "needs_reconnect",
            "Connect BigQuery again with an OAuth access token or Service Account JSON key.",
        )
    if not cleaned.startswith("{"):
        if _CONTROL_CHARS.search(cleaned) or any(ch.isspace() for ch in cleaned):
            raise ProviderError(
                "needs_reconnect", "Connect BigQuery again with a valid OAuth access token."
            )
        return cleaned, (cleaned,)

    sa = _parse_service_account(cleaned)
    now_float = time.time()  # noqa: TID251 - OAuth2 JWT assertion requires wall-clock iat/exp
    cache_key = hashlib.sha256(f"{sa.client_email}\0{sa.private_key}".encode()).hexdigest()
    bucket = _TOKEN_CACHE.setdefault(http, {})
    cached = bucket.get(cache_key)
    if cached is not None and cached[0] > now_float + 30.0:
        return cached[1], (sa.private_key, cached[1])

    token, expires_in = await _exchange_jwt_for_token(http, sa, int(now_float))
    if expires_in > 60:
        bucket[cache_key] = (now_float + expires_in - 30.0, token)
    return token, (sa.private_key, token)


async def _exchange_jwt_for_token(
    http: httpx.AsyncClient, sa: _ServiceAccount, now: int
) -> tuple[str, int]:
    assertion = _sign_service_account_jwt(sa, now)
    form_body = httpx.QueryParams(
        {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}
    )
    response = await api_responses.bounded_request(
        http,
        "POST",
        _GOOGLE_TOKEN_URL,
        params=None,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        },
        content=str(form_body).encode("ascii"),
        maximum=256 * 1024,
    )
    if response.is_error:
        raw_err = said_in(response) or "Google OAuth token exchange failed."
        message = _scrub(raw_err, (sa.private_key,))
        raise ProviderError(
            "token_refused" if response.status_code in (400, 401, 403) else "failed",
            f"BigQuery Service Account token exchange failed: {message}",
            status=response.status_code,
        )
    data = _parse_json_object(response, label="Google OAuth token endpoint")
    token = data.get("access_token")
    if not isinstance(token, str) or not token.strip():
        raise ProviderError(
            "token_refused", "Google OAuth token endpoint did not return an access_token."
        )
    expires_raw = data.get("expires_in", 300)
    expires_in = (
        int(expires_raw) if isinstance(expires_raw, int | float) and expires_raw > 60 else 0
    )
    return token, expires_in


def _validated_id(raw: object, pattern: re.Pattern[str], label: str) -> str:
    if not isinstance(raw, str) or not pattern.fullmatch(raw):
        raise ProviderError("failed", f"Invalid BigQuery {label}.")
    return raw


def _effective_location(config: _BigQueryConfig, arguments: Mapping[str, Any]) -> str | None:
    override = arguments.get("location")
    if override is None or override == "":
        return config.location
    if not isinstance(override, str) or not _LOCATION.fullmatch(override.strip()):
        raise ProviderError("failed", "Invalid BigQuery location.")
    return override.strip()


def _effective_max_bytes_billed(config: _BigQueryConfig, arguments: Mapping[str, Any]) -> int:
    override = arguments.get("max_bytes_billed")
    if override is None:
        return config.max_bytes_billed
    if isinstance(override, bool) or not isinstance(override, int):
        raise ProviderError("failed", "max_bytes_billed must be a positive integer.")
    if override < 1 or override > BIGQUERY_MAX_BYTES_BILLED_LIMIT:
        raise ProviderError(
            "failed",
            f"max_bytes_billed must be between 1 byte and 10 GiB"
            f" ({BIGQUERY_MAX_BYTES_BILLED_LIMIT} bytes).",
        )
    return override


async def _list_datasets(ctx: _CallContext, arguments: Json) -> httpx.Response:
    max_results = _bounded_int(arguments.get("max_results"), 50, 1, 100)
    params: dict[str, str] = {"maxResults": str(max_results)}
    if arguments.get("all") is True:
        params["all"] = "true"
    if filt := arguments.get("filter"):
        params["filter"] = str(filt)
    if page_token := arguments.get("page_token"):
        params["pageToken"] = str(page_token)
    url = f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}/datasets"
    return await _bq_request(ctx, "GET", url, params=params)


async def _get_dataset(ctx: _CallContext, arguments: Json) -> httpx.Response:
    dataset_id = _validated_id(arguments.get("dataset_id"), _DATASET_ID, "dataset_id")
    url = (
        f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}"
        f"/datasets/{quote(dataset_id, safe='')}"
    )
    return await _bq_request(ctx, "GET", url)


async def _list_tables(ctx: _CallContext, arguments: Json) -> httpx.Response:
    dataset_id = _validated_id(arguments.get("dataset_id"), _DATASET_ID, "dataset_id")
    max_results = _bounded_int(arguments.get("max_results"), 50, 1, 100)
    params: dict[str, str] = {"maxResults": str(max_results)}
    if page_token := arguments.get("page_token"):
        params["pageToken"] = str(page_token)
    url = (
        f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}"
        f"/datasets/{quote(dataset_id, safe='')}/tables"
    )
    return await _bq_request(ctx, "GET", url, params=params)


async def _get_table(ctx: _CallContext, arguments: Json) -> httpx.Response:
    dataset_id = _validated_id(arguments.get("dataset_id"), _DATASET_ID, "dataset_id")
    table_id = _validated_id(arguments.get("table_id"), _TABLE_ID, "table_id")
    params: dict[str, str] = {}
    if view := arguments.get("view"):
        if view not in ("BASIC", "STORAGE_STATS", "FULL"):
            raise ProviderError("failed", "view must be BASIC, STORAGE_STATS, or FULL.")
        params["view"] = str(view)
    url = (
        f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}"
        f"/datasets/{quote(dataset_id, safe='')}/tables/{quote(table_id, safe='')}"
    )
    return await _bq_request(ctx, "GET", url, params=params)


async def _list_table_data(ctx: _CallContext, arguments: Json) -> httpx.Response:
    dataset_id = _validated_id(arguments.get("dataset_id"), _DATASET_ID, "dataset_id")
    table_id = _validated_id(arguments.get("table_id"), _TABLE_ID, "table_id")
    params: dict[str, str] = {
        "maxResults": str(_bounded_int(arguments.get("max_results"), 100, 1, 1000))
    }
    if (start_index := arguments.get("start_index")) is not None:
        params["startIndex"] = str(_bounded_int(start_index, 0, 0, 10**12))
    if page_token := arguments.get("page_token"):
        params["pageToken"] = str(page_token)
    if selected_fields := arguments.get("selected_fields"):
        params["selectedFields"] = str(selected_fields)
    url = (
        f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}"
        f"/datasets/{quote(dataset_id, safe='')}/tables/{quote(table_id, safe='')}/data"
    )
    return await _bq_request(ctx, "GET", url, params=params)


async def _query_readonly(ctx: _CallContext, arguments: Json) -> httpx.Response:
    sql = validate_readonly_sql(arguments.get("query", ""))
    max_bytes = _effective_max_bytes_billed(ctx.config, arguments)
    dry_run = bool(arguments.get("dry_run", False))
    body: Json = {
        "query": sql,
        "useLegacySql": False,
        "useQueryCache": bool(arguments.get("use_query_cache", True)),
        "maxResults": _bounded_int(arguments.get("max_results"), 200, 1, 1000),
        "timeoutMs": _bounded_int(arguments.get("timeout_ms"), 30_000, 1000, 60_000),
        "maximumBytesBilled": str(max_bytes),
        "dryRun": dry_run,
    }
    if location := _effective_location(ctx.config, arguments):
        body["location"] = location
    if default_ds := arguments.get("default_dataset"):
        dataset_id = _validated_id(default_ds, _DATASET_ID, "default_dataset")
        body["defaultDataset"] = {"projectId": ctx.config.project_id, "datasetId": dataset_id}

    url = f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}/queries"
    raw_resp = await _raw_bq_request(ctx, "POST", url, body=body)
    if raw_resp.is_error:
        return _error_response(raw_resp, ctx.secret_values)

    raw_data = _parse_json_object(raw_resp)
    formatted = _format_query_response(raw_data, dry_run=dry_run, max_bytes_billed=max_bytes)
    sanitized = cast(Json, _strip_withheld(formatted))
    return httpx.Response(200, json=_bounded_payload(sanitized, _MAX_RESPONSE_BYTES))


async def _list_jobs(ctx: _CallContext, arguments: Json) -> httpx.Response:
    params: dict[str, str] = {
        "maxResults": str(_bounded_int(arguments.get("max_results"), 50, 1, 100)),
        "projection": str(arguments.get("projection", "minimal")),
    }
    if arguments.get("all_users") is True:
        params["allUsers"] = "true"
    if state_filter := arguments.get("state_filter"):
        if state_filter not in ("done", "pending", "running"):
            raise ProviderError("failed", "state_filter must be done, pending, or running.")
        params["stateFilter"] = str(state_filter)
    if page_token := arguments.get("page_token"):
        params["pageToken"] = str(page_token)
    url = f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}/jobs"
    return await _bq_request(ctx, "GET", url, params=params)


async def _get_job(ctx: _CallContext, arguments: Json) -> httpx.Response:
    job_id = _validated_id(arguments.get("job_id"), _JOB_ID, "job_id")
    params: dict[str, str] = {}
    if location := _effective_location(ctx.config, arguments):
        params["location"] = location
    url = (
        f"{_API_BASE}/projects/{quote(ctx.config.project_id, safe='')}"
        f"/jobs/{quote(job_id, safe='')}"
    )
    return await _bq_request(ctx, "GET", url, params=params)


_HANDLERS: dict[str, _ActionHandler] = {
    "list_datasets": _list_datasets,
    "get_dataset": _get_dataset,
    "list_tables": _list_tables,
    "get_table": _get_table,
    "list_table_data": _list_table_data,
    "query_readonly": _query_readonly,
    "list_jobs": _list_jobs,
    "get_job": _get_job,
}


def _bounded_int(raw: object, default: int, minimum: int, maximum: int) -> int:
    if raw is None:
        return default
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ProviderError("failed", "Expected an integer parameter.")
    if raw < minimum or raw > maximum:
        raise ProviderError("failed", f"Parameter must be between {minimum} and {maximum}.")
    return raw


async def _raw_bq_request(
    ctx: _CallContext,
    method: str,
    url: str,
    *,
    params: Mapping[str, str] | None = None,
    body: Json | None = None,
) -> httpx.Response:
    headers = {"Authorization": f"Bearer {ctx.token}", "Accept": "application/json"}
    content: bytes | None = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        content = json.dumps(body).encode("utf-8")
    return await api_responses.bounded_request(
        ctx.http,
        method,
        url,
        params=httpx.QueryParams(params) if params else None,
        headers=headers,
        content=content,
        maximum=_MAX_RAW_STREAM_BYTES,
    )


async def _bq_request(
    ctx: _CallContext,
    method: str,
    url: str,
    *,
    params: Mapping[str, str] | None = None,
    body: Json | None = None,
) -> httpx.Response:
    response = await _raw_bq_request(ctx, method, url, params=params, body=body)
    if response.is_error:
        return _error_response(response, ctx.secret_values)
    data = _parse_json_object(response)
    sanitized = cast(Json, _strip_withheld(data))
    return httpx.Response(200, json=_bounded_payload(sanitized, _MAX_RESPONSE_BYTES))


def _parse_json_object(response: httpx.Response, *, label: str = "BigQuery") -> Json:
    if not response.content:
        return {}
    try:
        parsed: object = response.json()
    except ValueError as error:
        raise ProviderError("failed", f"{label} returned invalid JSON.") from error
    if not isinstance(parsed, dict):
        raise ProviderError("failed", f"{label} returned an unexpected non-object response.")
    return cast(Json, parsed)


def _format_query_response(data: Json, *, dry_run: bool, max_bytes_billed: int) -> Json:
    columns = _extract_columns(data.get("schema"))
    rows = _extract_rows(data.get("rows"), columns)
    job_ref = data.get("jobReference")
    job_id = str(cast(Json, job_ref).get("jobId", "")) if isinstance(job_ref, dict) else ""
    payload: Json = {
        "job_id": job_id,
        "job_complete": bool(data.get("jobComplete", False)),
        "dry_run": dry_run,
        "cache_hit": bool(data.get("cacheHit", False)),
        "total_rows": _opt_int(data.get("totalRows")),
        "total_bytes_processed": _opt_int(data.get("totalBytesProcessed")),
        "total_bytes_billed": _opt_int(data.get("totalBytesBilled")),
        "maximum_bytes_billed": max_bytes_billed,
        "columns": columns,
        "rows": rows,
        "count": len(rows),
    }
    if page_token := data.get("pageToken"):
        payload["page_token"] = str(page_token)
    return payload


def _extract_columns(schema: object) -> list[str]:
    if not isinstance(schema, dict):
        return []
    fields_raw = cast(list[object], cast(Json, schema).get("fields") or [])
    return [
        str(cast(Json, field).get("name", f"col_{idx}"))
        for idx, field in enumerate(fields_raw)
        if isinstance(field, dict)
    ]


def _extract_rows(raw_rows: object, columns: list[str]) -> list[Json]:
    if not isinstance(raw_rows, list):
        return []
    rows: list[Json] = []
    for entry in cast(list[object], raw_rows):
        if not isinstance(entry, dict):
            continue
        cells_raw = cast(Json, entry).get("f")
        if not isinstance(cells_raw, list):
            continue
        row: Json = {}
        for idx, cell in enumerate(cast(list[object], cells_raw)):
            col_name = columns[idx] if idx < len(columns) else f"col_{idx}"
            row[col_name] = cast(Json, cell).get("v") if isinstance(cell, dict) else cell
        rows.append(row)
    return rows


def _opt_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _error_response(response: httpx.Response, secret_values: tuple[str, ...]) -> httpx.Response:
    status = response.status_code
    given = reasons(response)
    if status == 403 and given & {"rateLimitExceeded", "userRateLimitExceeded"}:
        status = 429
    raw_message = said_in(response) or f"BigQuery returned HTTP {response.status_code}."
    code = next(iter(sorted(given)), f"HTTP_{response.status_code}")
    return httpx.Response(
        status,
        json={"error": {"code": code, "message": _scrub(raw_message, secret_values)}},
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
    for key in _TRUNCATION_KEYS:
        items = payload.get(key)
        if not isinstance(items, list) or not items:
            continue
        trimmed = _trim_list_to_limit(payload, key, cast(list[object], items), limit)
        if trimmed is not None:
            return trimmed
    raise ProviderError(
        "failed",
        "BigQuery returned more data than Atlas's 2 MiB response limit."
        " Add a tighter LIMIT or SELECT fewer columns.",
    )


def _trim_list_to_limit(payload: Json, key: str, rows: list[object], limit: int) -> Json | None:
    low, high = 0, len(rows)
    while low < high:
        mid = (low + high + 1) // 2
        candidate = {**payload, key: rows[:mid], "count": mid, "truncated": True}
        if _encoded_size(candidate) <= limit:
            low = mid
        else:
            high = mid - 1
    trimmed = {**payload, key: rows[:low], "count": low, "truncated": True}
    return trimmed if _encoded_size(trimmed) <= limit else None


def _scrub(text: str, secret_values: tuple[str, ...]) -> str:
    cleaned = text
    for secret in secret_values:
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return redact(cleaned)
