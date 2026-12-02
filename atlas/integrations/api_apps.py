"""An app of the apps table reached through its own API (Copper, Tomba, and Nutshell, Icypeas,
FullEnrich, ZeroBounce, Coresignal and Smartlead with a key), with no code of the app's own: its
committed catalogue (`catalogues/<app id>.json`, built by a hand-run script from the vendor's
published API description or its documentation, never fetched at runtime) gives its actions, each
method's path, query and body parameters as one input schema. A call fills the method's path
(`api_catalogue.request`: no parameter steps out of its place in it), sends the body fields its
method always sends (`Method.sends`), goes only to the hosts the app's entry names, carries the
rep's token or key as the entry says (`ApiRoute.auth`, with the rep's login from the connection's
settings for Basic auth; a key in the query, Smartlead's and ZeroBounce's, never reaches a log, as
httpx's lines have it taken out, and goes in the body of a method taking it there, ZeroBounce's
batch check) with the entry's own headers. Sales apps enforce the shared sales-only policy,
including permitted relationship removal; other apps never send HTTP DELETE. Refusals become
ProviderError's kinds in the app's own words, the
answer headers its entry names become fields of the answer, and the fields its entry withholds
never leave here. Regional endpoints and identity parameters stay bound to verified connection
settings. Rich catalog schemas validate inputs, Mailgun forms are multipart, and Zoho partial
record failures remain failures. Identity reads verify both Zoho's user and organization."""

import base64
import functools
import json
import logging
import re
from collections.abc import Callable, Mapping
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
# One query parameter's value, as httpx sends it.
type _Value = str | int | float | bool | None

CATALOGUES = Path(__file__).resolve().parent / "catalogues"


@dataclass(frozen=True)
class _Carried:
    """How a call carries the rep's token or key: the headers it sends, and the query parameters
    it adds after the method's own."""

    headers: dict[str, str] = field(default_factory=dict[str, str])
    query: dict[str, str] = field(default_factory=dict[str, str])


# The query parameter a key travels as, where the app takes it so (Smartlead's, ZeroBounce's).
QUERY_KEY = "api_key"
# How each way of carrying the rep's token or key carries it, given it and the rep's login there
# (for Basic auth).
_AUTH: dict[ApiAuth, Callable[[str, str], _Carried]] = {
    "bearer": lambda token, _login: _Carried({"Authorization": f"Bearer {token}"}),
    "authorization": lambda key, _login: _Carried({"Authorization": key}),
    "apikey": lambda key, _login: _Carried({"apikey": key}),
    "basic": lambda key, login: _Carried(
        {"Authorization": "Basic " + base64.b64encode(f"{login}:{key}".encode()).decode()}
    ),
    "api_key": lambda key, _login: _Carried(query={QUERY_KEY: key}),
    "zoho": lambda token, _login: _Carried({"Authorization": f"Zoho-oauthtoken {token}"}),
}
# A key in a request's address, as httpx logs every request's address at INFO.
_KEY_IN_ADDRESS = re.compile(rf"([?&]{QUERY_KEY}=)[^&#\s\"']*")


class _KeysWithheld(logging.Filter):
    """Takes every key out of the addresses httpx logs, before any handler sees them."""

    def filter(self, record: logging.LogRecord) -> bool:
        said = record.getMessage()
        withheld = _KEY_IN_ADDRESS.sub(r"\1[withheld]", said)
        if withheld != said:
            record.msg, record.args = withheld, ()
        return True


# On the logger httpx logs each request on, so it is there before this module sends anything.
logging.getLogger("httpx").addFilter(_KeysWithheld())

# The JSON schema type of each type a catalogue names.
_TYPES = frozenset({"string", "integer", "number", "boolean", "array", "object"})


def methods(app: App, settings: Mapping[str, str] | None = None) -> dict[str, Method]:
    """Every method of the app's catalogue, by id, each at the app's API base as its entry has it
    now. Raises FileNotFoundError for an app with no catalogue."""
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
    return {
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
            input_schema=_bound_schema(entry.get("input_schema"), route),
            query_defaults=entry.get("query_defaults", {}),
        )
        for entry in _catalogue(app.id)
    }


def _bound_schema(schema: Json | None, route: ApiRoute) -> Json | None:
    if schema is None:
        return None
    bound = set(route.bound_parameters) | set(route.bound_body)
    return {
        **schema,
        "properties": {k: v for k, v in schema["properties"].items() if k not in bound},
        "required": [k for k in schema.get("required", []) if k not in bound],
    }


@functools.cache
def _catalogue(app_id: str) -> tuple[Json, ...]:
    catalogue: Json = json.loads((CATALOGUES / f"{app_id}.json").read_text())
    return tuple(cast(list[Json], catalogue["operations"]))


def actions(app: App) -> list[AppAction]:
    """Every method of the app's catalogue as an app action: its id, the vendor's words cut short,
    and one input schema for its path, query and body parameters. Sales-only exclusions are
    also enforced at dispatch."""
    return [
        AppAction(method.id, cut_short(method.about), _input_schema(method), hints=method.hints)
        for method in methods(app).values()
        if app.shelf not in SALES_SHELVES or app_runs(app, method.id) != "never"
    ]


def has_input_schema(app: App, action: str) -> bool:
    """Whether this action declares a complete schema rather than legacy descriptive types."""
    return any(entry["id"] == action and "input_schema" in entry for entry in _catalogue(app.id))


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
) -> Json:
    """The app's answer to its method `action` with `arguments` (each a path, query or body
    parameter of it), as the rep (`access_token` their token or key, `settings` the connection's,
    holding their login where the key travels with it): JSON as JSON, a list as `{"items": …}`,
    anything else as `{"text": …}`, with the answer headers its entry names as fields, without
    the fields the entry withholds. Sales-only exclusions are enforced here too. Raises
    ProviderError (`not_allowed`, nothing sent, for an excluded action or off-host address;
    `failed` for arguments the method doesn't take), httpx errors when the app doesn't answer."""
    response = await send(app, http, access_token, action, arguments, settings)
    if response.is_error:
        raise refusal(app.name, response)
    answer = answered(app, response)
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
) -> httpx.Response:
    """The app's response to its method `action` with `arguments`, as `run` sends it, whatever it
    says. Raises ProviderError with nothing sent, as `run` does; httpx errors when the app doesn't
    answer."""
    route = cast(ApiRoute, app.route)
    method = methods(app, settings).get(action)
    if method is None:
        raise ProviderError("not_found", f"{app.name} has no action {action}.")
    if method.input_schema is not None:
        validator = cast(Any, Draft202012Validator)(method.input_schema)
        error = next(validator.iter_errors(arguments), None)
        if error is not None:
            raise ProviderError("failed", f"{app.name}'s {action} wasn't sent: {error.message}")
    if app.id == "dataverse":
        from atlas.integrations import dataverse_api

        return await dataverse_api.send(http, access_token, action, arguments, settings or {})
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
    if action in route.idempotent_actions:
        headers["Idempotency-Key"] = api_request_identity.idempotency_key()
    for header, setting in route.bound_headers.items():
        value = (settings or {}).get(setting, "")
        if not value:
            raise ProviderError("needs_reconnect", f"Connect {app.name} again to set {setting}.")
        headers[header] = value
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


async def _prepared(
    app: App,
    method: Method,
    http: httpx.AsyncClient,
    access_token: str,
    action: str,
    arguments: Json,
    settings: Mapping[str, str] | None,
) -> Json:
    """Bind verified account fields and product-specific guards after public schema validation."""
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


def _content(method: Method, arguments: Json, key: Mapping[str, str]) -> tuple[bytes | None, str]:
    """The request's body: its fields given with those it always sends and the `key` fields of a
    method taking the key in its body, or the one argument holding the whole of it; none for a
    GET. Raises BadCall when the argument holding the whole body is left out."""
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
    """`value` as a query parameter takes it: words, numbers and true or false as they are,
    anything else as its JSON."""
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return json.dumps(value)


async def account(app: App, http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Who signed in, read through the action the app's entry names; an app with no such read is
    one account, whoever signs in, so signing in again replaces its connection. Raises
    OAuthError."""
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
    """The app's answer as an object, with each of `headers` it sent as the field named for it."""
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
    """`value` with every field named in `withheld` taken out, at any depth."""
    if isinstance(value, dict):
        return {
            str(name): _without(inner, withheld)
            for name, inner in cast(Json, value).items()
            if name not in withheld
        }
    if isinstance(value, list):
        return [_without(inner, withheld) for inner in cast(list[object], value)]
    return value
