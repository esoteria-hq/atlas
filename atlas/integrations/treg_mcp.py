"""Boundary policy, idempotency binding and error mapping for Treg's MCP server."""

import math
import re
from typing import Any, cast

from atlas.integrations.errors import ProviderError

MAX_PAID_CALL_USD = 25.0
PAID_ACTIONS: frozenset[str] = frozenset({"call", "call_media"})
ALLOWED_METHODS: frozenset[str] = frozenset({"GET", "POST", "HEAD"})

_ENDPOINT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*(?:\.[a-z0-9][a-z0-9_-]*)+$")
_SEGMENT_SPLIT = re.compile(r"[-_]+")

BLOCKED_PROVIDERS: frozenset[str] = frozenset(
    {
        "agentmail",
        "bland",
        "google-ads",
        "google-business-profile",
        "google-tag-manager",
        "lob",
        "mailgun",
        "meta-ads",
        "microsoft-advertising",
        "pinterest-ads",
        "postiz",
        "resend",
        "retell",
        "sendgrid",
        "slack",
        "snapchat-ads",
        "tiktok-ads",
        "twilio",
        "vapi",
    }
)

BLOCKED_SEGMENTS: frozenset[str] = frozenset(
    {
        "apikey",
        "archive",
        "budget",
        "buy",
        "cancel",
        "create",
        "delete",
        "destroy",
        "disable",
        "dm",
        "edit",
        "enable",
        "follow",
        "invite",
        "keys",
        "like",
        "manage",
        "mutate",
        "order",
        "patch",
        "pause",
        "provision",
        "publish",
        "purchase",
        "release",
        "remove",
        "reply",
        "resume",
        "retweet",
        "revoke",
        "schedule",
        "secret",
        "secrets",
        "send",
        "setup",
        "token",
        "tokens",
        "topup",
        "unfollow",
        "unlike",
        "update",
        "upload",
        "webhook",
        "webhooks",
        "write",
    }
)

_STRIPPED_HEADERS: frozenset[str] = frozenset(
    {
        "authorization",
        "idempotency-key",
        "x-treg-end-user",
        "x-treg-org",
        "x-treg-route-max-cost",
        "x-treg-token",
    }
)
_STRIPPED_FIELDS: frozenset[str] = frozenset({"authorization_method", "prior"})

_RATE_LIMIT_ERRORS: frozenset[str] = frozenset(
    {
        "org_concurrency_limit",
        "org_rate_limit",
        "provider_rate_limited",
        "share_busy",
        "team_backpressure",
    }
)


def _normalize_endpoint(raw: object) -> str:
    if not isinstance(raw, str):
        raise ProviderError("not_allowed", "Treg requires a catalog endpoint_id string.")
    endpoint_id = raw.strip().lower()
    if not endpoint_id or not _ENDPOINT_ID.fullmatch(endpoint_id):
        raise ProviderError(
            "not_allowed",
            "Treg only accepts curated catalog endpoint IDs (no raw URLs or custom paths).",
        )
    parts = endpoint_id.split(".")
    provider = parts[0]
    if provider.replace("_", "-") in BLOCKED_PROVIDERS:
        raise ProviderError(
            "not_allowed",
            f"Treg blocks outbound or account-mutating provider '{provider}'.",
        )
    tokens = {tok for part in parts[1:] for tok in _SEGMENT_SPLIT.split(part) if tok}
    if blocked := sorted(tokens & BLOCKED_SEGMENTS):
        raise ProviderError(
            "not_allowed",
            f"Treg blocks mutating or outbound side-effect endpoint segment '{blocked[0]}'.",
        )
    return endpoint_id


def _validate_max_cost(raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        raise ProviderError(
            "not_allowed",
            f"Treg requires a positive numeric max_cost_usd ceiling up to"
            f" ${MAX_PAID_CALL_USD:.2f}.",
        )
    value = float(raw)
    if not math.isfinite(value) or value <= 0 or value > MAX_PAID_CALL_USD:
        raise ProviderError(
            "not_allowed",
            f"Treg max_cost_usd must be greater than 0 and at most ${MAX_PAID_CALL_USD:.2f}.",
        )
    return value


def _validate_method(raw: object) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ProviderError("not_allowed", "Treg method must be GET, POST or HEAD.")
    method = raw.strip().upper()
    if method not in ALLOWED_METHODS:
        raise ProviderError(
            "not_allowed",
            f"Treg blocks HTTP method '{method}'; only GET, POST and HEAD are allowed.",
        )
    return method


def _clean_headers(raw: object) -> dict[str, str] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ProviderError("not_allowed", "Treg headers must be a JSON object of strings.")
    cleaned: dict[str, str] = {}
    for key, value in cast(dict[object, object], raw).items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ProviderError("not_allowed", "Treg headers must map strings to strings.")
        if key.strip().lower() in _STRIPPED_HEADERS:
            continue
        cleaned[key] = value
    return cleaned


def prepare_arguments(action: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize Treg MCP arguments before spend-card proposal or dispatch."""
    if action not in PAID_ACTIONS:
        return dict(arguments)
    if arguments.get("uploads") is not None:
        raise ProviderError("not_allowed", "Treg file uploads are not supported in Atlas.")
    endpoint_id = _normalize_endpoint(arguments.get("endpoint_id"))
    max_cost = _validate_max_cost(arguments.get("max_cost_usd"))
    method = _validate_method(arguments.get("method"))
    headers = _clean_headers(arguments.get("headers"))
    prepared = {k: v for k, v in arguments.items() if k not in _STRIPPED_FIELDS}
    prepared["endpoint_id"] = endpoint_id
    prepared["max_cost_usd"] = max_cost
    if method is not None:
        prepared["method"] = method
    if headers is not None:
        if headers:
            prepared["headers"] = headers
        else:
            prepared.pop("headers", None)
    return prepared


def with_idempotency(
    action: str, arguments: dict[str, Any], idempotency_key: str
) -> dict[str, Any]:
    """Attach the exact reviewed card idempotency key on paid Treg calls."""
    if action not in PAID_ACTIONS:
        return arguments
    return {**arguments, "idempotency_key": idempotency_key}


def _retry_seconds(raw: object) -> float | None:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        value = float(raw)
        return value if math.isfinite(value) and value >= 0 else None
    if isinstance(raw, str):
        try:
            value = float(raw.strip())
        except ValueError:
            return None
        return value if math.isfinite(value) and value >= 0 else None
    return None


def validate_answer(action: str, answer: dict[str, Any]) -> None:
    """Translate structured Treg MCP error payloads into actionable ProviderErrors."""
    raw_error = answer.get("error")
    if not isinstance(raw_error, str) or not raw_error.strip():
        return
    code = raw_error.strip().lower()
    raw_status = answer.get("status")
    status = (
        raw_status if isinstance(raw_status, int) and not isinstance(raw_status, bool) else None
    )
    if code == "not_authenticated" or status == 401:
        raise ProviderError(
            "token_refused",
            "Treg needs you to sign in again from Connectors.",
            status=401,
        )
    if code in {"insufficient_balance", "funds_required"}:
        raise ProviderError(
            "not_allowed",
            "Your Treg team balance does not cover this call. Top up at https://treg.to/app or"
            " connect your own provider key in Treg.",
            status=status or 402,
        )
    if code == "route_max_cost":
        raise ProviderError(
            "not_allowed",
            "This Treg call exceeded max_cost_usd and was refused without charge. Narrow the"
            " request or raise max_cost_usd.",
            status=402,
        )
    if code == "own_key_required":
        raise ProviderError(
            "not_allowed",
            "This Treg endpoint requires your own provider key connected in Treg.",
            status=status or 403,
        )
    if code in {"member_spend_cap_reached", "trial_allowance_reached"}:
        raise ProviderError(
            "not_allowed",
            "Your Treg account reached its daily spend or trial cap.",
            status=429,
        )
    if code in _RATE_LIMIT_ERRORS or status == 429:
        raise ProviderError(
            "rate_limited",
            f"Treg is busy ({raw_error}); try again shortly.",
            retry_after=_retry_seconds(answer.get("retry_after")),
            status=429,
        )
    if action not in PAID_ACTIONS or answer.get("whose_error") == "treg":
        detail = answer.get("detail")
        extra = f": {detail}" if isinstance(detail, str) and detail.strip() else ""
        raise ProviderError("failed", f"Treg refused {action} ({raw_error}){extra}.", status=status)
