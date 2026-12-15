"""How a provider's refusal reaches Atlas: one of a few plain kinds, with words for the user, and
what the provider itself said of it, wherever its answer puts that."""

from typing import Any, Literal, cast

import httpx

from atlas.authority import AuthorityChanged as AuthorityChanged
from atlas.authority import check_research
from atlas.connection_problems import record_problem
from atlas.integrations.sign_out_reasons import SignOutReason
from atlas.text_security import redact, redact_log

# `token_refused`: the provider refused the access token, which a refreshed one may cure;
# `needs_reconnect`: the user's sign-in is gone, and only connecting again brings it back.
type ProblemKind = Literal[
    "token_refused", "needs_reconnect", "not_allowed", "rate_limited", "not_found", "failed"
]


def observe_problem(error: "ProviderError", connection: str) -> None:
    """Record a terminal refusal after bounded recovery; successful retries record nothing."""
    invalid_request = error.kind == "failed" and error.status in (400, 422)
    category = (
        "invalid_request"
        if invalid_request
        else {
            "token_refused": "reconnect_required",
            "needs_reconnect": "reconnect_required",
            "not_allowed": "access_denied",
            "rate_limited": "transient_failure",
            "not_found": "not_found",
            "failed": "provider_failure",
        }[error.kind]
    )
    next_step = {
        "reconnect_required": "Reconnect this account; do not bypass through a browser.",
        "access_denied": "Resolve access with the user; do not bypass through a browser.",
        "invalid_request": (
            "Inspect the error and object schema (for example describe_object), fix the query or "
            "parameters, and retry."
        ),
    }.get(category, "Report the failure; use bounded recovery.")
    record_problem(
        {
            "category": category,
            "connection": connection,
            "message": str(error),
            "next_step": next_step,
        }
    )


# Why a provider that is `rate_limited` makes Atlas wait, as the user is told while it does.
BUSY = "it's busy"
# How much of a provider's own words about a refusal Atlas passes on, and where its answer may put
# them.
_SAID_CHARS = 300
_SAID_AT = ("errors.message", "error.message", "message", "error_description", "error", "detail")
# Requests that change nothing at the provider, so one it failed on can be asked again.
_READS = frozenset({"GET", "HEAD", "OPTIONS"})
TRANSIENT_NETWORK_ERRORS: tuple[type[Exception], ...] = (
    httpx.NetworkError,
    httpx.TimeoutException,
    httpx.RemoteProtocolError,
    httpx.ProxyError,
    ConnectionError,
)


def brief_network_error(error: BaseException) -> str:
    """One redacted line naming a transient network failure, for a warning log."""
    detail = " ".join(redact_log(str(error)).split())
    name = type(error).__name__
    return f"{name}: {_cut_short(detail)}" if detail else name


class ProviderError(Exception):
    """A provider refused or failed a request; `str(error)` says why in plain words.
    `retry_after` is how long a busy provider asked Atlas to wait, in seconds, when it said;
    `wait_reason` why it makes Atlas wait, in the user's words ("it's busy"); `status` the HTTP
    status it answered, and `said` what it said of the refusal in its own words (`said_in`),
    when a client records them. `uncertain` preserves an unconfirmed external effect independently
    of the HTTP status."""

    def __init__(
        self,
        kind: ProblemKind,
        message: str,
        *,
        retry_after: float | None = None,
        wait_reason: str = BUSY,
        status: int | None = None,
        said: str = "",
        uncertain: bool = False,
        sign_out_reason: SignOutReason | None = None,
    ) -> None:
        super().__init__(redact(message))
        self.kind: ProblemKind = kind
        self.retry_after = retry_after
        self.wait_reason = wait_reason
        self.status = status
        self.said = redact(said)
        self.uncertain = uncertain
        self.sign_out_reason: SignOutReason | None = sign_out_reason


class HeldForApproval(ProviderError):
    """The provider took the change but holds it for one of its own approvers before making it
    (Stripe's approval rules on an agent-tagged key): it isn't made, and isn't refused either, so
    asking again would only file another request. `str(error)` says so in the user's words."""

    def __init__(self, message: str) -> None:
        super().__init__("not_allowed", message)


class MeetingCancelled(ProviderError):
    """The calendar has the meeting asked for, cancelled: a `not_found` its asker can tell from a
    calendar with no such event."""

    def __init__(self) -> None:
        super().__init__("not_found", "This meeting was cancelled.")


def still_allowed() -> None:
    """Check the call's authority again (`authority.check_research`) once its request has waited
    its turn in a provider's pace, before it goes: what the user took back during the wait (a
    paused or stopped campaign, the work stopped) never goes. Raises ProviderError `not_allowed`,
    as the check before the wait does, since nothing has gone."""
    try:
        check_research()
    except AuthorityChanged as error:
        raise ProviderError("not_allowed", str(error)) from error


def may_have_done(error: ProviderError) -> bool:
    """Whether the provider failed on its own side (a 5xx) rather than refusing: it may have done
    the request before failing, so a spend or send it cut off ends `unknown`, never `failed`."""
    return error.uncertain or (error.status is not None and error.status >= 500)


def busy(response: httpx.Response) -> bool:
    """Whether `response` says the provider is busy and did nothing, so Atlas may wait and ask
    again: a 429 always, a 503 only for a read. A 503 on a write can come after the provider
    made it (an email that went), so it is a failure that may have done the request."""
    if response.status_code == 429:
        return True
    try:
        method = response.request.method
    except RuntimeError:
        return False
    return response.status_code == 503 and method in _READS


def provider_error(provider: str, response: httpx.Response) -> ProviderError:
    """The error a refused `response` from `provider` ("Google", "Microsoft") stands for."""
    status, given = response.status_code, reasons(response)
    if status == 401:
        return ProviderError("token_refused", f"{provider} no longer accepts Atlas's sign-in.")
    if busy(response) or given & {"rateLimitExceeded", "userRateLimitExceeded"}:
        return ProviderError(
            "rate_limited",
            f"{provider} says Atlas is asking too often.",
            retry_after=retry_after(response),
            status=status,
        )
    if status == 403 and given & {
        "insufficientPermissions",
        "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
        "ErrorAccessDenied",
        "Authorization_RequestDenied",
        "AccessDenied",
    }:
        return ProviderError(
            "not_allowed", f"The user didn't allow Atlas this in {provider}.", status=status
        )
    # Drive's refusal of a file `drive.file` doesn't cover, which it hides as it does with a 404
    # (https://developers.google.com/workspace/drive/api/guides/handle-errors).
    if status == 404 or status == 403 and "appNotAuthorizedToFile" in given:
        return ProviderError("not_found", f"{provider} has no such item.")
    said = said_in(response)
    message = (
        f"{provider} answered with an error ({status}): {said}"
        if said and status < 500
        else f"{provider} answered with an error ({status})."
    )
    return ProviderError("failed", message, status=status, said=said)


def provider_refusal(provider: str, response: httpx.Response) -> ProviderError:
    """`provider_error`, keeping what the provider said of the refusal (`said`), for one the user
    is told of in its words: Drive saying the user's storage is full."""
    error = provider_error(provider, response)
    error.said = said_in(response)
    return error


def reasons(response: httpx.Response) -> set[str]:
    """The reason codes in an error body, Google's (`errors[].reason`, `details[].reason`) and
    Microsoft's alike; empty when there are none."""
    try:
        body: object = response.json()
    except ValueError:
        return set()
    error = cast(dict[str, Any], body).get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return set()
    entries = [
        cast(dict[str, Any], entry)
        for key in ("errors", "details")
        for entry in cast(list[object], cast(dict[str, Any], error).get(key) or [])
        if isinstance(entry, dict)
    ]
    found = {str(entry.get("reason")) for entry in entries if entry.get("reason")}
    # Microsoft names its reason in the error's own code.
    code = cast(dict[str, Any], error).get("code")
    return found | ({code} if isinstance(code, str) else set())


def retry_after(response: httpx.Response) -> float | None:
    """How long a busy provider asked Atlas to wait (Retry-After), in seconds; None when it
    didn't say or gave a date."""
    value = response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _first_object(body: object) -> dict[str, Any] | None:
    if isinstance(body, list):
        items = cast(list[object], body)
        body = items[0] if items else None
    return cast(dict[str, Any], body) if isinstance(body, dict) else None


def _at_path(record: dict[str, Any], path: str) -> object:
    current: object = record
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = cast(dict[object, object], current).get(part)
    return current


def said_in(response: httpx.Response) -> str:
    """What the provider said of its refusal in `response`, wherever its answer puts it, spaces
    made single and cut short; empty when it said nothing Atlas can read."""
    try:
        body: object = response.json()
    except ValueError:
        text = " ".join(redact(response.text).split())
        return text[:_SAID_CHARS] if text and not text.startswith("<") else ""
    record = _first_object(body)
    if record is None:
        return ""
    code, msg = record.get("errorCode"), record.get("message")
    if isinstance(code, str) and code.strip() and isinstance(msg, str) and msg.strip():
        return _cut_short(" ".join(redact(f"{code.strip()}: {msg.strip()}").split()))
    for path in _SAID_AT:
        found = _at_path(record, path)
        if isinstance(found, str) and found.strip():
            return _cut_short(" ".join(redact(found).split()))
    return ""


def _cut_short(words: str) -> str:
    return words if len(words) <= _SAID_CHARS else words[: _SAID_CHARS - 1].rstrip() + "…"
