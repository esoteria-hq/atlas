"""An app of the apps table reached through its own API, with no code of the app's own: its
committed catalogue (`catalogues/<app id>.json`, built by a hand-run script, never fetched at
runtime) gives its actions. A call goes only to the hosts the app's entry names, carries the user's
token or key as the entry says (`ApiRoute.auth`), and a key in the query never reaches a log."""

import base64
import functools
import json
import logging
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlencode, urlsplit

import httpx
from jsonschema import Draft202012Validator

from atlas.apps import ApiAuth, ApiRoute, App
from atlas.authority import check_research
from atlas.credential_privacy import without_secrets
from atlas.crm_account import CrmAccount
from atlas.integrations import (
    api_preparations,
    api_regions,
    api_request_identity,
    api_responses,
    api_tenants,
    app_actions,
)
from atlas.integrations.api_catalogue import BadCall, Method, request
from atlas.integrations.app_actions import AppAction, cut_short
from atlas.integrations.errors import ProviderError, busy, retry_after, said_in
from atlas.integrations.oauth import Account, OAuthError
from atlas.integrations.tokens import Tokens
from atlas.sales_arguments import check_arguments
from atlas.sales_policy import DENIED, SALES_SHELVES, app_runs

type Json = dict[str, Any]
type _Value = str | int | float | bool | None

CATALOGUES = Path(__file__).resolve().parent / "catalogues"


@dataclass(frozen=True)
class _Carried:
    headers: dict[str, str] = field(default_factory=dict[str, str])
    query: dict[str, str] = field(default_factory=dict[str, str])


# The query parameter a key travels as, where the app takes it so (Smartlead's, ZeroBounce's).
QUERY_KEY = "api_key"
# How each way of carrying the user's token or key carries it, given it and the user's login there.
_AUTH: dict[ApiAuth, Callable[[str, str], _Carried]] = {
    "bearer": lambda token, _login: _Carried({"Authorization": f"Bearer {token}"}),
    "authorization": lambda key, _login: _Carried({"Authorization": key}),
    "apikey": lambda key, _login: _Carried({"apikey": key}),
    "x_api_key": lambda key, _login: _Carried({"x-api-key": key}),
    "basic": lambda key, login: _Carried(
        {"Authorization": "Basic " + base64.b64encode(f"{login}:{key}".encode()).decode()}
    ),
    "api_key": lambda key, _login: _Carried(query={QUERY_KEY: key}),
    "zoho": lambda token, _login: _Carried({"Authorization": f"Zoho-oauthtoken {token}"}),
    "ssws": lambda key, _login: _Carried({"Authorization": f"SSWS {key}"}),
    "dd_api_key": lambda key, _login: _Carried({"DD-API-KEY": key}),
    "pagerduty": lambda key, _login: _Carried({"Authorization": f"Token token={key}"}),
}
# A key in a request's address, as httpx logs every request's address at INFO.
_KEY_IN_ADDRESS = re.compile(rf"([?&]{QUERY_KEY}=)[^&#\s\"']*")


class _KeysWithheld(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        said = record.getMessage()
        withheld = _KEY_IN_ADDRESS.sub(r"\1[withheld]", said)
        if withheld != said:
            record.msg, record.args = withheld, ()
        return True


# On the logger httpx logs each request on, so it is there before this module sends anything.
logging.getLogger("httpx").addFilter(_KeysWithheld())

_TYPES = frozenset({"string", "integer", "number", "boolean", "array", "object"})
_CACHE_LIMIT = 256
_VALIDATOR_LIMIT = 1024
_METHODS_CACHE: OrderedDict[tuple[str, str], tuple[App, tuple[Json, ...], dict[str, Method]]] = (
    OrderedDict()
)
_ACTIONS_CACHE: OrderedDict[str, tuple[App, tuple[Json, ...], tuple[AppAction, ...]]] = (
    OrderedDict()
)
_SCHEMA_ACTION_IDS: OrderedDict[str, tuple[tuple[Json, ...], frozenset[str]]] = OrderedDict()
_VALIDATORS: OrderedDict[tuple[str, str], tuple[Json, Any]] = OrderedDict()


def _base_url(app: App, settings: Mapping[str, str] | None) -> str:
    route = cast(ApiRoute, app.route)
    base = route.base
    if route.region_bases and settings is not None:
        region = settings.get("region", "")
        if region not in route.region_bases:
            raise ProviderError(
                "needs_reconnect", f"Connect {app.name} again to choose its region."
            )
        base = route.region_bases[region]
    if route.tenant_setting and settings is not None:
        base = api_tenants.base(route, settings)
    return base


def _methods_cached(app: App, base: str) -> dict[str, Method]:
    entries = _catalogue(app.id)
    key = (app.id, base)
    cached = _METHODS_CACHE.get(key)
    if cached is not None and cached[0] is app and cached[1] is entries:
        _METHODS_CACHE.move_to_end(key)
        return cached[2]
    route = cast(ApiRoute, app.route)
    bound = frozenset(route.bound_parameters) | frozenset(route.bound_body)
    built = {
        entry["id"]: Method(
            id=entry["id"],
            http_method=entry["method"],
            url=base + entry["path"],
            about=entry["about"],
            parameters=entry["parameters"],
            body=entry.get("body"),
            product=app.name,
            hints=entry.get("hints", ""),
            reads=entry["reads"],
            refused=None,
            family=entry.get("family", ""),
            whole_body=entry.get("whole_body", ""),
            content_type=entry.get("content_type", "application/json"),
            sends=entry.get("sends", {}),
            key_in_body=entry.get("key_in_body", False),
            input_schema=_bound_schema(entry.get("input_schema"), bound),
            query_defaults=entry.get("query_defaults", {}),
        )
        for entry in entries
    }
    _METHODS_CACHE[key] = (app, entries, built)
    if len(_METHODS_CACHE) > _CACHE_LIMIT:
        _METHODS_CACHE.popitem(last=False)
    return built


def _validator(app_id: str, action: str, schema: Json) -> Any:
    key = (app_id, action)
    cached = _VALIDATORS.get(key)
    if cached is not None and cached[0] is schema:
        _VALIDATORS.move_to_end(key)
        return cached[1]
    validator = cast(Any, Draft202012Validator)(schema)
    _VALIDATORS[key] = (schema, validator)
    if len(_VALIDATORS) > _VALIDATOR_LIMIT:
        _VALIDATORS.popitem(last=False)
    return validator


def methods(app: App, settings: Mapping[str, str] | None = None) -> dict[str, Method]:
    """Every method of the app's catalogue, by id, each at the app's API base as its entry has it
    now. Raises FileNotFoundError for an app with no catalogue."""
    return dict(_methods_cached(app, _base_url(app, settings)))


def _bound_schema(schema: Json | None, bound: frozenset[str]) -> Json | None:
    if schema is None:
        return None
    return {
        **schema,
        "properties": {k: v for k, v in schema["properties"].items() if k not in bound},
        "required": [k for k in schema.get("required", []) if k not in bound],
    }


@functools.cache
def _catalogue(app_id: str) -> tuple[Json, ...]:
    catalogue: Json = json.loads((CATALOGUES / f"{app_id}.json").read_text(encoding="utf-8"))
    return tuple(cast(list[Json], catalogue["operations"]))


def actions(app: App) -> list[AppAction]:
    """Every method of the app's catalogue as an app action: its id, the vendor's words cut short,
    and one input schema for its path, query and body parameters. Sales-only exclusions are
    also enforced at dispatch."""
    entries = _catalogue(app.id)
    cached = _ACTIONS_CACHE.get(app.id)
    if cached is not None and cached[0] is app and cached[1] is entries:
        _ACTIONS_CACHE.move_to_end(app.id)
        return list(cached[2])
    built = tuple(
        AppAction(method.id, cut_short(method.about), _input_schema(method), hints=method.hints)
        for method in _methods_cached(app, cast(ApiRoute, app.route).base).values()
        if app.shelf not in SALES_SHELVES or app_runs(app, method.id) != "never"
    )
    _ACTIONS_CACHE[app.id] = (app, entries, built)
    if len(_ACTIONS_CACHE) > _CACHE_LIMIT:
        _ACTIONS_CACHE.popitem(last=False)
    return list(built)


def has_input_schema(app: App, action: str) -> bool:
    """Whether this action declares a complete schema rather than legacy descriptive types."""
    entries = _catalogue(app.id)
    cached = _SCHEMA_ACTION_IDS.get(app.id)
    if cached is not None and cached[0] is entries:
        _SCHEMA_ACTION_IDS.move_to_end(app.id)
        return action in cached[1]
    ids = frozenset(entry["id"] for entry in entries if "input_schema" in entry)
    _SCHEMA_ACTION_IDS[app.id] = (entries, ids)
    if len(_SCHEMA_ACTION_IDS) > _CACHE_LIMIT:
        _SCHEMA_ACTION_IDS.popitem(last=False)
    return action in ids


def _input_schema(method: Method) -> Json:
    if method.input_schema is not None:
        return method.input_schema
    properties: Json = {}
    required: list[str] = []
    for name, about in method.parameters.items():
        properties[name] = _property(str(about.get("type", "")), str(about.get("about", "")))
        if about.get("required") or about.get("in") == "path":
            required.append(name)
    for name, described in (method.body or {}).items():
        kind, _, words = described.partition(": ")
        properties[name] = _property(kind, words)
    # A call is sent with these arguments alone (`api_catalogue.request` refuses any other).
    schema: Json = {"type": "object", "properties": properties, "additionalProperties": False}
    return schema | ({"required": required} if required else {})


def _property(kind: str, about: str) -> Json:
    described: Json = {"type": kind} if kind in _TYPES else {}
    return described | ({"description": about} if about else {})


async def run(
    app: App,
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
    secrets: Mapping[str, str] | None = None,
    *,
    idempotency_key: str | None = None,
) -> Json:
    """The app's answer to its method `action` with `arguments`, as the user (`access_token` their
    token or key, `settings` the connection's): JSON as JSON, a list as `{"items": …}`, anything
    else as `{"text": …}`, without the fields the entry withholds. Raises ProviderError
    (`not_allowed`, nothing sent, for an excluded action or off-host address; `failed` for
    arguments the method doesn't take), httpx errors when the app doesn't answer."""
    response = await send(
        app,
        http,
        access_token,
        action,
        arguments,
        settings,
        secrets,
        idempotency_key=idempotency_key,
    )
    if response.is_error:
        if app.id == "monid":
            from atlas.integrations import monid_api

            if mapped := monid_api.refusal(response):
                raise mapped
        raise refusal(app.name, response)
    answer = answered(app, response)
    if app.id == "monid":
        from atlas.integrations import monid_api

        monid_api.validate_answer(action, answer)
    if app.id == "twilio":
        from atlas.integrations import twilio_messaging

        twilio_messaging.validate_answer(action, answer, settings or {})
    if app.id == "whatsapp_business":
        from atlas.integrations import whatsapp_messaging

        whatsapp_messaging.validate_answer(action, answer)
    return answer


def answered(app: App, response: httpx.Response) -> Json:
    """The app's answer in `response`, as `run` gives it."""
    route = cast(ApiRoute, app.route)
    answer = _answer(response, route.answer_headers)
    answer = cast(Json, _without(answer, frozenset(route.withheld)))
    answer = without_secrets(answer, credentials=False) if app.shelf in SALES_SHELVES else answer
    failed = app.id == "firecrawl" and answer.get("success") is False
    if app.id in {"zoho_crm", "zoho_desk"}:
        failed = answer.get("status") == "error" or "errorCode" in answer
        records = answer.get("data")
        if isinstance(records, list):
            failed |= any(
                isinstance(item, dict) and cast(Json, item).get("status") == "error"
                for item in cast(list[object], records)
            )
    if failed:
        raise ProviderError(
            "failed",
            f"{app.name} reported a failure or partial result. Inspect each result"
            f" before retrying: {json.dumps(answer)}",
            status=response.status_code,
        )
    return answer


async def send(
    app: App,
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None = None,
    secrets: Mapping[str, str] | None = None,
    *,
    idempotency_key: str | None = None,
) -> httpx.Response:
    """The app's response to its method `action` with `arguments`, as `run` sends it, whatever it
    says. Raises ProviderError with nothing sent, as `run` does; httpx errors when the app doesn't
    answer."""
    route = cast(ApiRoute, app.route)
    method = _methods_cached(app, _base_url(app, settings)).get(action)
    if method is None:
        raise ProviderError("not_found", f"{app.name} has no action {action}.")
    if method.input_schema is not None:
        validator = _validator(app.id, action, method.input_schema)
        error = next(validator.iter_errors(arguments), None)
        if error is not None:
            raise ProviderError("failed", f"{app.name}'s {action} wasn't sent: {error.message}")
    custom = await _send_custom_api(
        _CustomCall(app.id, http, access_token, action, arguments, settings or {}, secrets)
    )
    if custom is not None:
        return custom
    arguments = await _prepared(app, method, http, access_token, action, arguments, settings)
    fields = method.body or {}
    login = (settings or {}).get(route.login, "") if route.login else route.basic_user
    carried = _AUTH[route.auth](access_token, login)
    # A method taking the key in its body rather than the query (ZeroBounce's batch check).
    in_body = carried.query if method.key_in_body else {}
    try:
        url, query = request(method, {k: v for k, v in arguments.items() if k not in fields})
        content, content_type = _content(method, arguments, in_body)
    except BadCall as bad:
        raise ProviderError("failed", f"{app.name}'s {action} wasn't sent: {bad}") from bad
    parts = urlsplit(url)
    hosts = (
        (urlsplit(api_tenants.origin(route, settings or {})).hostname,)
        if route.tenant_setting
        else route.hosts
    )
    if parts.scheme != "https" or parts.hostname not in hosts or parts.port is not None:
        raise ProviderError(
            "not_allowed", f"{parts.hostname} isn't {app.name}'s API, so Atlas sent nothing there."
        )
    headers = {**route.headers, **carried.headers}
    _apply_idempotency_header(headers, route, method, action, idempotency_key)
    _apply_bound_headers(app, route, headers, settings, secrets)
    if content is not None:
        headers["Content-Type"] = content_type
    query = {**method.query_defaults, **query}
    params = [*query_parameters(query), *(() if in_body else carried.query.items())]
    if route.response_bytes:
        return await api_responses.bounded_request(
            http,
            method.http_method,
            url,
            params=httpx.QueryParams(params),
            content=content,
            headers=headers,
            maximum=route.response_bytes,
        )
    check_research()
    return await http.request(
        method.http_method, url, params=params, content=content, headers=headers
    )


def _apply_idempotency_header(
    headers: dict[str, str],
    route: ApiRoute,
    method: Method,
    action: str,
    idempotency_key: str | None,
) -> None:
    idempotency_header = route.idempotency_header or "Idempotency-Key"
    if action in route.idempotent_actions:
        headers[idempotency_header] = idempotency_key or api_request_identity.idempotency_key()
        return
    if method.http_method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return
    if idempotency_key:
        headers[idempotency_header] = idempotency_key
    elif route.idempotency_header:
        with suppress(ProviderError):
            headers[route.idempotency_header] = api_request_identity.idempotency_key()


async def _prepared(
    app: App,
    method: Method,
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None,
) -> Json:
    for parameter, setting in cast(ApiRoute, app.route).bound_parameters.items():
        if parameter in method.parameters:
            value = (settings or {}).get(setting, "")
            if not value:
                raise ProviderError(
                    "needs_reconnect", f"Connect {app.name} again to set {setting}."
                )
            arguments = {**arguments, parameter: value}
    sales = app.shelf in SALES_SHELVES
    if sales:
        if app_runs(app, action) == "never":
            raise ProviderError("not_allowed", DENIED)
        try:
            check_arguments(app.id, action, arguments)
        except ValueError as error:
            raise ProviderError("not_allowed", str(error)) from error
    if method.http_method == "DELETE" and not sales:
        raise ProviderError("not_allowed", f"Atlas never deletes anything in {app.name}.")
    for name, setting in cast(ApiRoute, app.route).bound_body.items():
        if name in (method.body or {}):
            value = (settings or {}).get(setting, "")
            if not value:
                raise ProviderError(
                    "needs_reconnect", f"Connect {app.name} again to set {setting}."
                )
            arguments = {**arguments, name: value}
    if app.id == "twilio":
        from atlas.integrations import twilio_messaging

        await twilio_messaging.before_call(
            app, http, access_token, action, arguments, settings or {}
        )
    if app.id in {"agentmail", "glean"}:
        from atlas.integrations import mail_knowledge_api

        await mail_knowledge_api.before_call(
            app, http, access_token, action, arguments, settings or {}
        )
    if app.id == "whatsapp_business":
        from atlas.integrations import whatsapp_messaging

        await whatsapp_messaging.before_call(http, access_token, action, arguments, settings or {})
    arguments = api_preparations.prepare(app.id, action, arguments, settings or {})
    return arguments


@dataclass(frozen=True)
class _CustomCall:
    app_id: str
    http: httpx.AsyncClient
    access_token: str
    method_name: str
    arguments: Json
    settings: Mapping[str, str]
    secrets: Mapping[str, str] | None


async def _send_custom_api(call: _CustomCall) -> httpx.Response | None:
    if call.app_id == "dataverse":
        from atlas.integrations import dataverse_api

        return await dataverse_api.send(
            call.http, call.access_token, call.method_name, call.arguments, call.settings
        )
    if call.app_id == "aws":
        from atlas.integrations import aws_api

        return await aws_api.send(
            call.access_token, call.method_name, call.arguments, call.settings, call.secrets
        )
    if call.app_id == "google_ads":
        from atlas.integrations import google_ads_api

        dev_token = (call.secrets or {}).get("developer_token", "")
        return await google_ads_api.send(
            call.http,
            (call.access_token, dev_token),
            call.method_name,
            call.arguments,
            call.settings,
        )
    if call.app_id == "plaid":
        from atlas.integrations import plaid_api

        plaid_secret = (call.secrets or {}).get("plaid_secret", "")
        return await plaid_api.send(
            call.http,
            (call.access_token, plaid_secret),
            call.method_name,
            call.arguments,
            call.settings,
        )
    senders = _token_custom_senders()
    sender = senders.get(call.app_id)
    if sender is None:
        return None
    return await sender(
        call.http, call.access_token, call.method_name, call.arguments, call.settings
    )


def _token_custom_senders() -> Mapping[
    str,
    Callable[
        [httpx.AsyncClient, str, str, Json, Mapping[str, str]],
        Awaitable[httpx.Response],
    ],
]:
    from atlas.integrations import (
        bigquery_api,
        box_api,
        google_analytics_api,
        google_search_console_api,
        instagram_api,
        meta_ads_api,
        mixpanel_api,
        shopify_api,
        snowflake_api,
        square_api,
        workday_api,
        zoom_api,
    )

    return {
        "bigquery": bigquery_api.send,
        "snowflake": snowflake_api.send,
        "shopify": shopify_api.send,
        "google_analytics": google_analytics_api.send,
        "google_search_console": google_search_console_api.send,
        "meta_ads": meta_ads_api.send,
        "square": square_api.send,
        "instagram": instagram_api.send,
        "mixpanel": mixpanel_api.send,
        "box": box_api.send,
        "zoom": zoom_api.send,
        "workday": workday_api.send,
    }


def _apply_bound_headers(
    app: App,
    route: ApiRoute,
    headers: dict[str, str],
    settings: Mapping[str, str] | None,
    secrets: Mapping[str, str] | None,
) -> None:
    for header, setting in route.bound_headers.items():
        value = (settings or {}).get(setting, "")
        if not value:
            raise ProviderError("needs_reconnect", f"Connect {app.name} again to set {setting}.")
        headers[header] = value
    for header, secret_name in route.bound_secret_headers.items():
        value = (secrets or {}).get(secret_name, "")
        if not value:
            raise ProviderError(
                "needs_reconnect", f"Connect {app.name} again to set {secret_name}."
            )
        headers[header] = value
    if app.id == "monid" and (workspace_id := (settings or {}).get("workspace_id")):
        headers["x-workspace-id"] = workspace_id


def _content(method: Method, arguments: Json, key: Mapping[str, str]) -> tuple[bytes | None, str]:
    if method.http_method == "GET":
        return None, method.content_type
    if method.whole_body:
        if method.whole_body not in arguments:
            raise BadCall(f"{method.id} needs {method.whole_body}.")
        return json.dumps(arguments[method.whole_body]).encode(), method.content_type
    fields = method.body or {}
    given = {name: value for name, value in arguments.items() if name in fields}
    body = {**given, **method.sends, **key}
    if method.content_type == "application/x-www-form-urlencoded":
        return urlencode(query_parameters(body)).encode(), method.content_type
    if method.content_type == "multipart/form-data":
        parts = [(name, (None, str(value))) for name, value in query_parameters(body)]
        encoded = httpx.Request("POST", method.url, files=parts)
        return encoded.read(), encoded.headers["Content-Type"]
    return json.dumps(body).encode(), method.content_type


def query_parameters(query: Json) -> list[tuple[str, _Value]]:
    """The query parameters as sent: a list as its name repeated, an object spread as OpenAPI's
    deepObject style has it (`filter[status]=open`, a list in it as `filter[tags][]`)."""
    sent: list[tuple[str, _Value]] = []
    for name, value in query.items():
        if isinstance(value, dict):
            sent += _spread(name, cast(Json, value))
        elif isinstance(value, list):
            sent += [(name, _scalar(item)) for item in cast(list[object], value)]
        else:
            sent.append((name, _scalar(value)))
    return sent


def _spread(name: str, value: Json) -> list[tuple[str, _Value]]:
    spread: list[tuple[str, _Value]] = []
    for key, inner in value.items():
        if isinstance(inner, dict):
            spread += _spread(f"{name}[{key}]", cast(Json, inner))
        elif isinstance(inner, list):
            spread += [(f"{name}[{key}][]", _scalar(item)) for item in cast(list[object], inner)]
        else:
            spread.append((f"{name}[{key}]", _scalar(inner)))
    return spread


def _scalar(value: object) -> _Value:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return json.dumps(value)


async def account(app: App, http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in, read through the action the app's entry names; an app with no such read is
    one account, whoever signs in, so signing in again replaces its connection. Raises
    OAuthError."""
    if app.id == "monid":
        from atlas.integrations import monid_api

        try:
            return await monid_api.resolve_account(http, tokens)
        except httpx.HTTPError as error:
            raise OAuthError("profile_failed", str(error)) from error
    read = app.who_signed_in
    if read is None:
        return Account("", "")
    try:
        settings = {}
        route = cast(ApiRoute, app.route)
        if route.region_bases:
            settings = {
                "region": api_regions.region_for_domain(app, tokens.api_domain),
                "organization": tokens.organization,
            }
        answer = await run(
            app, http, tokens.access_token, read.action, dict(read.arguments), settings
        )
        identity = app_actions.signed_in(app, read, answer)
        if app.id in {"zoho_crm", "zoho_desk"}:
            org = await run(app, http, tokens.access_token, "get_organization", {}, settings)
            org_id = app_actions.field_at(org, "org.0.id" if app.id == "zoho_crm" else "id")
            if not org_id or (app.id == "zoho_desk" and org_id != tokens.organization):
                raise OAuthError("no_account", "Zoho did not verify the selected organization.")
            member = identity.member
            if app.id == "zoho_crm":
                return Account(
                    identity.address,
                    identity.name,
                    crm=CrmAccount(
                        org_id,
                        app_actions.field_at(org, "org.0.company_name"),
                        tokens.api_domain,
                        member,
                    ),
                )
            return Account(
                identity.address,
                identity.name,
                team=f"{settings['region']}:{org_id}",
                member=member,
            )
    except (ProviderError, httpx.HTTPError) as error:
        raise OAuthError("profile_failed", str(error)) from error
    return identity


def refusal(name: str, response: httpx.Response) -> ProviderError:
    """The error a refused `response` from the app `name` stands for, in its own words where it
    gave some: a 401 a refused token, busy (`errors.busy`, with how long it asked Atlas to wait),
    403 not allowed, 404 not found, anything else failed; each with the status, so a 5xx is
    known to may have done the request."""
    status = response.status_code
    said = said_in(response)
    words = f"{name} said: {said}" if said else f"{name} answered with an error ({status})."
    if status == 401:
        return ProviderError(
            "token_refused", f"{name} no longer accepts Atlas's sign-in.", status=status
        )
    if busy(response):
        asking = f"{name} says Atlas is asking too often." + (f" It said: {said}" if said else "")
        return ProviderError(
            "rate_limited", asking, retry_after=retry_after(response), status=status
        )
    if status == 403:
        return ProviderError("not_allowed", words, status=status)
    if status == 404:
        return ProviderError("not_found", words, status=status)
    return ProviderError("failed", words, status=status)


def _answer(response: httpx.Response, headers: Mapping[str, str]) -> Json:
    kept = {
        field: response.headers[name] for name, field in headers.items() if name in response.headers
    }
    if not response.content:
        return kept
    try:
        answer: object = response.json()
    except ValueError:
        return {"text": response.text, **kept}
    return {**(cast(Json, answer) if isinstance(answer, dict) else {"items": answer}), **kept}


def _without(value: object, withheld: frozenset[str]) -> object:
    if isinstance(value, dict):
        return {
            str(name): _without(inner, withheld)
            for name, inner in cast(Json, value).items()
            if name not in withheld
        }
    if isinstance(value, list):
        return [_without(inner, withheld) for inner in cast(list[object], value)]
    return value
