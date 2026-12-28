"""Boundary policy, workspace resolution and error mapping for Monid's REST API."""

import re
from typing import Any, cast

import httpx

from atlas.integrations.errors import ProviderError
from atlas.integrations.oauth import Account, OAuthError
from atlas.integrations.tokens import Tokens
from atlas.workspace import Workspace

BASE_URL = "https://api.monid.ai/v1"
MAX_PAID_RUN_USD = 25.0

_PROVIDER_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]{0,79}$")
_ENDPOINT_CHARS = re.compile(r"^/[A-Za-z0-9/_{}.:@-]+$")
_SEGMENT_SPLIT = re.compile(r"[-_.:]+")

FREE_READONLY_PREFIXES: tuple[tuple[str, str], ...] = (
    ("sft", "/free/"),
    ("tinyfish", "/free/"),
    ("defillama", "/free/"),
    ("keenable", "/promo/"),
)
FREE_READONLY_EXACT: frozenset[tuple[str, str]] = frozenset(
    {
        ("apollo", "/mixed_people/api_search"),
    }
)

BLOCKED_PROVIDERS: frozenset[str] = frozenset(
    {
        "lob",
        "monid",
        "twilio",
        "vapi",
        "bland",
        "retell",
        "resend",
        "sendgrid",
        "mailgun",
        "agentmail",
    }
)
BLOCKED_PATH_SEGMENTS: frozenset[str] = frozenset(
    {
        "provision",
        "release",
        "delete",
        "destroy",
        "remove",
        "cancel",
        "send",
        "calls",
        "call",
        "sms",
        "messages",
        "message",
        "postcards",
        "letters",
        "checks",
        "browser-sessions",
        "browser-profiles",
        "setup-session",
        "setup-save",
        "setup-cancel",
        "topup",
        "webhooks",
        "api-keys",
        "promo-codes",
        "purchase",
        "buy",
        "order",
    }
)


def _normalize_target(arguments: dict[str, Any]) -> tuple[str, str]:
    raw_provider = arguments.get("provider")
    raw_endpoint = arguments.get("endpoint")
    if not isinstance(raw_provider, str) or not isinstance(raw_endpoint, str):
        raise ProviderError("not_allowed", "Monid requires string provider and endpoint values.")
    provider = raw_provider.strip().lower()
    endpoint = raw_endpoint.strip()
    if not endpoint.startswith("/"):
        endpoint = "/" + endpoint
    if (
        not _PROVIDER_SLUG.fullmatch(provider)
        or not _ENDPOINT_CHARS.fullmatch(endpoint)
        or ".." in endpoint
        or "//" in endpoint
    ):
        raise ProviderError("not_allowed", "Monid rejected an invalid provider or endpoint path.")
    return provider, endpoint


def _is_free_readonly(provider: str, endpoint: str) -> bool:
    if (provider, endpoint) in FREE_READONLY_EXACT:
        return True
    return any(
        provider == allowed_provider and endpoint.startswith(prefix)
        for allowed_provider, prefix in FREE_READONLY_PREFIXES
    )


def _is_blocked_side_effect(provider: str, endpoint: str) -> bool:
    if provider.replace("_", "-") in BLOCKED_PROVIDERS:
        return True
    for raw_segment in endpoint.strip("/").split("/"):
        segment = raw_segment.lower()
        if not segment:
            continue
        if segment.replace("_", "-") in BLOCKED_PATH_SEGMENTS:
            return True
        if any(tok in BLOCKED_PATH_SEGMENTS for tok in _SEGMENT_SPLIT.split(segment) if tok):
            return True
    return False


def prepare_arguments(action: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Validate Monid run arguments at the boundary before sending anything to api.monid.ai."""
    if action == "inspect":
        provider, endpoint = _normalize_target(arguments)
        return {**arguments, "provider": provider, "endpoint": endpoint}
    if action == "run_free":
        provider, endpoint = _normalize_target(arguments)
        if not _is_free_readonly(provider, endpoint) or _is_blocked_side_effect(provider, endpoint):
            raise ProviderError(
                "not_allowed",
                f"{provider}{endpoint} is not on Atlas's free read-only Monid allowlist. "
                "Use run_paid for paid read-only endpoints.",
            )
        cleaned = {k: v for k, v in arguments.items() if k != "maxCost"}
        return {**cleaned, "provider": provider, "endpoint": endpoint}
    if action == "run_paid":
        provider, endpoint = _normalize_target(arguments)
        if _is_blocked_side_effect(provider, endpoint):
            raise ProviderError(
                "not_allowed",
                f"{provider}{endpoint} has outbound, resource or billing side effects and "
                "cannot run through Atlas's Monid read-only connector.",
            )
        raw_max = arguments.get("maxCost")
        if (
            isinstance(raw_max, bool)
            or not isinstance(raw_max, int | float)
            or raw_max <= 0
            or raw_max > MAX_PAID_RUN_USD
        ):
            raise ProviderError(
                "not_allowed",
                f"Monid run_paid requires maxCost between $0.000001 and ${MAX_PAID_RUN_USD:.2f}.",
            )
        return {**arguments, "provider": provider, "endpoint": endpoint, "maxCost": float(raw_max)}
    return arguments


def validate_answer(action: str, answer: dict[str, Any]) -> None:
    """Turn Monid's 200 BLOCKED control response into an explicit refusal."""
    if action in {"run_free", "run_paid"} and answer.get("status") == "BLOCKED":
        detail = (
            answer.get("message")
            or answer.get("reason")
            or "A workspace budget or run cap stopped this run."
        )
        raise ProviderError("not_allowed", f"Monid blocked this run: {detail}")


def refusal(response: httpx.Response) -> ProviderError | None:
    """Map Monid-specific HTTP error codes to user-actionable refusals."""
    status = response.status_code
    try:
        body: object = response.json()
    except ValueError:
        body = {}
    data = cast(dict[str, Any], body) if isinstance(body, dict) else {}
    error_code = str(data.get("errorCode", ""))
    message = str(data.get("message", "")).strip()
    if status == 402 or error_code == "WALLET_INSUFFICIENT_FUNDS":
        return ProviderError(
            "not_allowed",
            "Your Monid wallet balance is too low for this run. Top up at "
            "https://app.monid.ai/wallet or use Monid's free endpoints "
            "(sft/free/* or tinyfish/free/*).",
            status=status,
        )
    if error_code == "MAX_COST_EXCEEDED":
        detail = f" ({message})" if message else ""
        return ProviderError(
            "not_allowed",
            f"Monid refused the run because its estimated cost exceeded maxCost{detail}.",
            status=status,
        )
    if error_code == "FREE_LOOKUPS_USED":
        return ProviderError(
            "rate_limited",
            "Your Monid workspace reached its free tier rate limit. Wait for the window to reset "
            "or propose a paid read with run_paid.",
            status=status,
        )
    if status == 410 or error_code == "ENDPOINT_RETIRED":
        detail = f": {message}" if message else ""
        return ProviderError(
            "not_found",
            f"That Monid endpoint is retired{detail}. Run discover to find a replacement.",
            status=status,
        )
    return None


async def resolve_account(http: httpx.AsyncClient, tokens: Tokens) -> Account:
    """Read the signed-in Monid user and workspace, selecting one if the token lacks org context."""
    auth_headers = {"Authorization": f"Bearer {tokens.access_token}"}
    me = await http.get(f"{BASE_URL}/auth/whoami", headers=auth_headers)
    workspace_id = ""
    if me.status_code == 403 or (me.is_success and not _workspace_id(_json(me))):
        workspace_id = await _first_workspace_id(http, auth_headers)
        me = await http.get(
            f"{BASE_URL}/auth/whoami",
            headers={**auth_headers, "x-workspace-id": workspace_id},
        )
    if not me.is_success:
        raise OAuthError("profile_failed", f"Monid refused /v1/auth/whoami ({me.status_code}).")
    payload = _json(me)
    user = _obj(payload.get("user"))
    workspace = _obj(payload.get("workspace"))
    user_id = _text(user.get("userId"))
    ws_id = _text(workspace.get("workspaceId")) or workspace_id
    if not user_id or not ws_id:
        raise OAuthError("no_account", "Monid didn't return both user and workspace identity.")
    email = _text(user.get("email")).lower()
    username = _text(user.get("username"))
    ws_name = _text(workspace.get("name")) or _text(workspace.get("slug")) or ws_id
    address = email or f"{user_id}@monid.local"
    display = username or ws_name
    return Account(
        address=address,
        name=display,
        workspace=Workspace(ws_id, ws_name, ""),
        member=user_id,
    )


async def _first_workspace_id(http: httpx.AsyncClient, auth_headers: dict[str, str]) -> str:
    listed = await http.get(f"{BASE_URL}/auth/workspaces", headers=auth_headers)
    if not listed.is_success:
        raise OAuthError("no_account", f"Monid refused /v1/auth/workspaces ({listed.status_code}).")
    workspaces = _json(listed).get("workspaces")
    if isinstance(workspaces, list):
        for item in cast(list[object], workspaces):
            ws_id = _text(_obj(item).get("workspaceId"))
            if ws_id:
                return ws_id
    raise OAuthError("no_account", "Your Monid account has no workspace to connect.")


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        parsed: object = response.json()
    except ValueError:
        return {}
    return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}


def _obj(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _workspace_id(payload: dict[str, Any]) -> str:
    return _text(_obj(payload.get("workspace")).get("workspaceId"))
