"""Brokered @1Password tools (`GetOnePasswordStatus`, `RequestOnePasswordLogins`,
`FillOnePasswordLogin`) keeping approved secrets strictly in 10-minute memory leases."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from atlas.approvals import onepassword_leases
from atlas.approvals.onepassword_leases import BrokeredLoginLease, LoginPart
from atlas.integrations import onepassword_provider
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.integrations.cloud_computer_private_fill import (
    PrivateFieldFill,
    PrivateFillReceipt,
)
from atlas.store import onepassword_broker as store
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    FinishedCall,
    InARun,
    JsonObject,
    ToolContext,
    invalid_arguments,
    register,
    tool_error,
)
from atlas.tools.users_chat import in_users_chat
from atlas.web_origins import web_origin


@dataclass
class _Hooks:
    show_request: Callable[[store.OnePasswordLoginRequest], None] | None = None


_hooks = _Hooks()

_STATUS_DESCRIPTION = (
    "Inspect this profile's non-secret 1Password pairing state, local app detection, and active "
    "10-minute lease count. Do not use this to inspect Atlas Vault entries (use ListVaultEntries) "
    "or ask for a login directly (use RequestOnePasswordLogins). Returns JSON with connection "
    "state, mode, auto-fill flag, detected platform, and active lease count."
)
_REQUEST_DESCRIPTION = (
    "Ask the user in their current chat to approve 1 to 5 logins from 1Password into temporary "
    "10-minute memory-only leases for browser filling. Do not use when logins are saved in the "
    "Atlas Vault (use FillVaultLogin), when the user wants a typed card form (use "
    "RequestUserForm), or in unattended routines/subagents. Returns approved immediately if "
    "active leases cover the origins, a not_connected fallback if disconnected, or pending while "
    "waiting for user approval."
)
_FILL_DESCRIPTION = (
    "Fill an approved 1Password login (username, password, and/or split-box TOTP) from its "
    "active 10-minute memory lease directly into targeted fields on the current cloud browser "
    "page. Do not use without an approved request_id from RequestOnePasswordLogins or with Atlas "
    "Vault logins (use FillVaultLogin). Returns filled field statuses without revealing any value."
)


def show_requests_with(callback: Callable[[store.OnePasswordLoginRequest], None] | None) -> None:
    """Register the live WebSocket publisher for 1Password fill progress updates."""
    _hooks.show_request = callback


def _notify_request(request: store.OnePasswordLoginRequest | None) -> None:
    if request is not None and _hooks.show_request is not None:
        _hooks.show_request(request)


class GetOnePasswordStatusArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OnePasswordLoginAsk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site: Annotated[str, Field(min_length=1, max_length=120, description="Display site name.")]
    origin: Annotated[
        str,
        Field(min_length=1, max_length=512, description="Exact login origin URL (https://...)."),
    ]
    label: Annotated[
        str, Field(min_length=1, max_length=160, description="User-facing account or login label.")
    ]
    parts: Annotated[
        list[LoginPart],
        Field(
            default_factory=lambda: ["username", "password"],
            min_length=1,
            max_length=3,
            description="Login fields requested for fill (`username`, `password`, `totp`).",
        ),
    ]


class RequestOnePasswordLoginsArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: Annotated[
        str,
        Field(
            min_length=1,
            max_length=300,
            description="Concise goal explaining what task this sign-in unlocks.",
        ),
    ]
    reason: Annotated[
        str,
        Field(
            min_length=1,
            max_length=500,
            description="Specific reason why Atlas needs these 1Password logins right now.",
        ),
    ]
    logins: Annotated[
        list[OnePasswordLoginAsk],
        Field(
            min_length=1,
            max_length=5,
            description="1 to 5 site logins requested for this task.",
        ),
    ]


class OnePasswordFieldTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: Annotated[int | None, Field(default=None, description="Snapshot element ref number.")]
    selector: Annotated[str | None, Field(default=None, description="CSS selector for input.")]
    label: Annotated[str | None, Field(default=None, description="Visible input field label.")]


class FillOnePasswordLoginArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: Annotated[
        str,
        Field(
            min_length=1,
            description="Approved 1Password request id from RequestOnePasswordLogins.",
        ),
    ]
    origin: Annotated[
        str,
        Field(
            min_length=1,
            max_length=512,
            description="Exact origin URL of the active login page.",
        ),
    ]
    username_field: Annotated[
        OnePasswordFieldTarget | None,
        Field(default=None, description="Target for the username or email field."),
    ]
    password_field: Annotated[
        OnePasswordFieldTarget | None,
        Field(default=None, description="Target for the password field."),
    ]
    totp_field: Annotated[
        OnePasswordFieldTarget | None,
        Field(default=None, description="Target for the TOTP / one-time code field."),
    ]
    submit: Annotated[
        bool,
        Field(
            default=False,
            description=(
                "Press Enter after filling a lone TOTP field (ignored for multi-field fills)."
            ),
        ),
    ]


def _target_present(target: OnePasswordFieldTarget | None) -> bool:
    if target is None:
        return False
    return (
        target.ref is not None
        or bool(target.selector and target.selector.strip())
        or bool(target.label and target.label.strip())
    )


async def get_onepassword_status(arguments: JsonObject, context: ToolContext) -> str:
    """Return non-secret 1Password pairing status, device detection, and active lease count."""
    try:
        GetOnePasswordStatusArguments.model_validate(arguments)
    except ValidationError as error:
        return invalid_arguments(error)
    now = context.clock().timestamp()
    state = onepassword_provider.load_state()
    return json.dumps(
        {
            "connected": state.connected,
            "mode": state.mode,
            "account_label": state.account_label,
            "app_version": state.app_version,
            "auto_fill": state.auto_fill,
            "active_leases": onepassword_leases.active_count(now),
            "detected_on_device": state.detected_on_device,
            "detected_platform": state.detected_platform,
            "pairing_error": state.pairing_error,
        },
        ensure_ascii=False,
    )


def _covering_request_id(
    session_id: str,
    requested: list[tuple[str, tuple[LoginPart, ...]]],
    now: float,
) -> tuple[str | None, dict[str, str], float | None]:
    by_origin: dict[str, str] = {}
    earliest_expiry: float | None = None
    first_request_id: str | None = None
    for origin, parts in requested:
        lease = onepassword_leases.find_covering_lease(session_id, origin, parts, now)
        if lease is None:
            return None, {}, None
        by_origin[origin] = lease.request_id
        if first_request_id is None:
            first_request_id = lease.request_id
        if earliest_expiry is None or lease.expires_at < earliest_expiry:
            earliest_expiry = lease.expires_at
    return first_request_id, by_origin, earliest_expiry


def _validated_specs(
    parsed: RequestOnePasswordLoginsArguments,
) -> tuple[list[store.RequestedLoginSpec], list[tuple[str, tuple[LoginPart, ...]]]] | str:
    if not parsed.goal.strip() or not parsed.reason.strip():
        return tool_error("RequestOnePasswordLogins requires non-empty `goal` and `reason`.")
    specs: list[store.RequestedLoginSpec] = []
    needed: list[tuple[str, tuple[LoginPart, ...]]] = []
    for entry in parsed.logins:
        origin = web_origin(entry.origin)
        if not origin:
            return tool_error(
                f"Origin {entry.origin!r} must be a valid http(s) origin (e.g. https://github.com)."
            )
        parts = tuple(dict.fromkeys(entry.parts))
        specs.append(
            store.RequestedLoginSpec(
                site=entry.site.strip(),
                origin=origin,
                label=entry.label.strip(),
                parts=parts,
            )
        )
        needed.append((origin, parts))
    return specs, needed


def _create_pending_card(
    context: ToolContext,
    parsed: RequestOnePasswordLoginsArguments,
    specs: list[store.RequestedLoginSpec],
    now: float,
) -> str:
    if not in_users_chat(context):
        return tool_error(
            "Only the user's own current chat may request 1Password logins for approval."
        )
    tool_call_id = context.run_state.tool_call_id or f"opcall-{uuid.uuid4().hex[:12]}"
    task_id = context.run_state.task.id if context.run_state.task is not None else None
    created = store.create_request(
        context.database,
        spec=store.NewLoginRequest(
            session_id=context.session_id,
            task_id=task_id,
            tool_call_id=tool_call_id,
            goal=parsed.goal.strip(),
            reason=parsed.reason.strip(),
            logins=specs,
            expires_at=now + onepassword_leases.LEASE_TTL_SECONDS,
        ),
        now=now,
    )
    return json.dumps(
        {
            "status": "pending",
            "request_id": created.id,
            "expires_at": created.expires_at,
            "origins": [spec.origin for spec in created.logins],
            "message": (
                "Waiting for the user to approve this 1Password login card (expires in 10 minutes)."
            ),
        },
        ensure_ascii=False,
    )


async def request_onepassword_logins(arguments: JsonObject, context: ToolContext) -> str:
    """Request user approval in chat for 1–5 1Password logins via a 10-minute brokered lease."""
    try:
        parsed = RequestOnePasswordLoginsArguments.model_validate(arguments)
    except ValidationError as error:
        return invalid_arguments(error)
    validated = _validated_specs(parsed)
    if isinstance(validated, str):
        return validated
    specs, coverage_needed = validated
    now = context.clock().timestamp()
    state = onepassword_provider.load_state()
    if not state.connected:
        return json.dumps(
            {
                "status": "not_connected",
                "connect_available": state.detected_on_device,
                "detected_platform": state.detected_platform,
                "fallback": "RequestUserForm",
                "message": (
                    "1Password is not connected for this profile. Invite the user to connect "
                    "1Password in Connectors/Settings or fall back cleanly to RequestUserForm."
                ),
            },
            ensure_ascii=False,
        )
    covering_id, by_origin, expires_at = _covering_request_id(
        context.session_id, coverage_needed, now
    )
    if covering_id is not None:
        return json.dumps(
            {
                "status": "approved",
                "request_id": covering_id,
                "request_ids_by_origin": by_origin,
                "expires_at": expires_at,
                "origins": [spec.origin for spec in specs],
                "message": (
                    "Active 10-minute 1Password leases already cover these logins. "
                    "Call FillOnePasswordLogin next."
                ),
            },
            ensure_ascii=False,
        )
    return _create_pending_card(context, parsed, specs, now)


async def _send_private_fill(
    computer: CloudComputer,
    asker: Asker,
    fields: list[PrivateFieldFill],
    *,
    origin: str,
    submit_after_fill: bool,
) -> PrivateFillReceipt:
    return await computer.private.fill(
        fields,
        origin=origin,
        asker=asker,
        submit_after_fill=submit_after_fill,
    )


def _build_fill_fields(
    lease: BrokeredLoginLease, parsed: FillOnePasswordLoginArguments
) -> list[PrivateFieldFill]:
    specs: list[
        tuple[LoginPart, Literal["username", "password", "otp"], OnePasswordFieldTarget | None]
    ] = [
        ("username", "username", parsed.username_field),
        ("password", "password", parsed.password_field),
        ("totp", "otp", parsed.totp_field),
    ]
    fields: list[PrivateFieldFill] = []
    for part, kind, target in specs:
        value = lease.parts.get(part)
        if value is None or target is None:
            continue
        if not _target_present(target):
            raise ValueError(f"{part}_field must specify one of `ref`, `selector`, or `label`.")
        fields.append(
            PrivateFieldFill(
                id=part,
                value=value,
                kind=kind,
                ref=target.ref,
                selector=target.selector,
                label=target.label,
            )
        )
    return fields


async def _fill_with_one_retry(
    context: ToolContext,
    fields: list[PrivateFieldFill],
    *,
    origin: str,
    submit_after_fill: bool,
) -> PrivateFillReceipt:
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            return await ask_cloud_computer(
                context,
                lambda computer, asker: _send_private_fill(
                    computer,
                    asker,
                    fields,
                    origin=origin,
                    submit_after_fill=submit_after_fill,
                ),
            )
        except (CloudComputerError, httpx.HTTPError, TimeoutError) as error:
            last_error = error
    assert last_error is not None
    raise last_error


def _expired_response(
    database: ToolContext,
    request_id: str,
    origin: str,
    now: float,
) -> str:
    _notify_request(store.mark_expired(database.database, request_id, now=now))
    return json.dumps(
        {
            "status": "expired",
            "error_code": "approval_expired",
            "request_id": request_id,
            "origin": origin,
            "message": (
                "1Password login approval expired after 10 minutes. Ask the user again "
                "with RequestOnePasswordLogins."
            ),
        },
        ensure_ascii=False,
    )


def _load_active_lease(
    context: ToolContext,
    req: store.OnePasswordLoginRequest,
    target_origin: str,
    now: float,
) -> BrokeredLoginLease | str:
    if req.status in ("declined", "ended", "expired"):
        return json.dumps(
            {
                "status": req.status,
                "request_id": req.id,
                "origin": target_origin,
                "error_code": req.error_code or "approval_expired",
                "message": (
                    f"1Password request {req.id} is {req.status} and cannot be filled. "
                    "Call RequestOnePasswordLogins again if sign-in is still needed."
                ),
            },
            ensure_ascii=False,
        )
    try:
        return onepassword_leases.read_valid(req.id, target_origin, now)
    except onepassword_leases.LeaseExpired:
        return _expired_response(context, req.id, target_origin, now)
    except onepassword_leases.LeaseMissing:
        if req.expires_at <= now:
            return _expired_response(context, req.id, target_origin, now)
        return tool_error(
            f"No approved 1Password lease found for {target_origin} under {req.id!r}."
        )


def _settle_fill_receipt(
    context: ToolContext,
    request_id: str,
    target_origin: str,
    receipt: PrivateFillReceipt,
) -> str:
    finish_time = context.clock().timestamp()
    result_fields = [
        {"id": item.id, "status": item.status, "reason": item.reason, "detail": item.detail}
        for item in receipt.fields
    ]
    bad_fields = [item for item in receipt.fields if item.status != "filled"]
    if bad_fields:
        first_bad = bad_fields[0]
        _notify_request(
            store.mark_failed(
                context.database,
                request_id,
                error_code=f"field_{first_bad.status}",
                error_message=first_bad.detail or f"Could not fill {first_bad.id}.",
                now=finish_time,
            )
        )
        return json.dumps(
            {
                "status": "failed",
                "error_code": f"field_{first_bad.status}",
                "request_id": request_id,
                "origin": target_origin,
                "fields": result_fields,
                "message": (
                    "One or more targeted login fields could not be filled cleanly; take a fresh "
                    "snapshot and retry with updated targets."
                ),
            },
            ensure_ascii=False,
        )
    _notify_request(store.mark_filled(context.database, request_id, now=finish_time))
    return json.dumps(
        {
            "status": "filled",
            "request_id": request_id,
            "origin": target_origin,
            "fields": result_fields,
            "submitted": receipt.submitted,
            "message": (
                "Filled the approved 1Password login directly into the page; values stay hidden."
            ),
        },
        ensure_ascii=False,
    )


async def _execute_targeted_fill(
    context: ToolContext,
    req: store.OnePasswordLoginRequest,
    fields: list[PrivateFieldFill],
    target_origin: str,
    *,
    submit_otp: bool,
) -> str:
    try:
        receipt = await _fill_with_one_retry(
            context, fields, origin=target_origin, submit_after_fill=submit_otp
        )
    except Stopped:
        return tool_error(STOPPED)
    except (CloudComputerError, httpx.HTTPError, TimeoutError) as error:
        _notify_request(
            store.mark_failed(
                context.database,
                req.id,
                error_code="extension_sleeping",
                error_message=str(error),
                now=context.clock().timestamp(),
            )
        )
        return json.dumps(
            {
                "status": "failed",
                "error_code": "extension_sleeping",
                "request_id": req.id,
                "origin": target_origin,
                "message": (
                    "1Password desktop extension did not respond after retrying once; the user "
                    "can wake it and retry."
                ),
            },
            ensure_ascii=False,
        )
    return _settle_fill_receipt(context, req.id, target_origin, receipt)


def _resolve_fill_fields(
    lease: BrokeredLoginLease, parsed: FillOnePasswordLoginArguments
) -> list[PrivateFieldFill] | str:
    try:
        fields = _build_fill_fields(lease, parsed)
    except ValueError as error:
        return tool_error(str(error))
    if not fields:
        available = sorted(lease.parts)
        return tool_error(
            f"Supply at least one matching field target for {available}; nothing was typed."
        )
    return fields


def _prepare_fill(
    arguments: JsonObject, context: ToolContext
) -> tuple[store.OnePasswordLoginRequest, str, list[PrivateFieldFill], bool, float] | str:
    try:
        parsed = FillOnePasswordLoginArguments.model_validate(arguments)
    except ValidationError as error:
        return invalid_arguments(error)
    target_origin = web_origin(parsed.origin)
    if not target_origin:
        return tool_error(
            f"Origin {parsed.origin!r} must be a valid http(s) origin (e.g. https://github.com)."
        )
    req = store.find_request(context.database, parsed.request_id)
    if req is None or req.session_id != context.session_id:
        return tool_error("No 1Password request matches that `request_id` in this session.")
    now = context.clock().timestamp()
    lease_or_err = _load_active_lease(context, req, target_origin, now)
    if isinstance(lease_or_err, str):
        return lease_or_err
    fields_or_err = _resolve_fill_fields(lease_or_err, parsed)
    if isinstance(fields_or_err, str):
        return fields_or_err
    submit_otp = bool(parsed.submit and [field.kind for field in fields_or_err] == ["otp"])
    return req, target_origin, fields_or_err, submit_otp, now


async def fill_onepassword_login(arguments: JsonObject, context: ToolContext) -> str:
    """Fill an approved 10-minute 1Password memory lease via `CloudComputer.private.fill`."""
    prepared = _prepare_fill(arguments, context)
    if isinstance(prepared, str):
        return prepared
    req, target_origin, fields, submit_otp, now = prepared
    if req.status in ("approved", "failed"):
        _notify_request(store.mark_filling(context.database, req.id, now=now))
    return await _execute_targeted_fill(context, req, fields, target_origin, submit_otp=submit_otp)


def _request_ends_run(call: FinishedCall) -> bool:
    return bool(call.ok and call.result.get("status") == "pending")


register(
    "GetOnePasswordStatus",
    {
        "description": _STATUS_DESCRIPTION,
        "parameters": GetOnePasswordStatusArguments.model_json_schema(),
    },
    get_onepassword_status,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("check", "1Password status"),
    status="signing_in",
    effects=Effects(acts=False),
)

register(
    "RequestOnePasswordLogins",
    {
        "description": _REQUEST_DESCRIPTION,
        "parameters": RequestOnePasswordLoginsArguments.model_json_schema(),
    },
    request_onepassword_logins,
    check_fn=browser_configured,
    ends_run=_request_ends_run,
    device="cloud computer",
    namespace="cloud-computer",
    step=("ask", "you to approve a 1Password login"),
    status="signing_in",
    waits_on="answer",
    in_a_run=InARun(honest_waiting=True),
)

register(
    "FillOnePasswordLogin",
    {
        "description": _FILL_DESCRIPTION,
        "parameters": FillOnePasswordLoginArguments.model_json_schema(),
    },
    fill_onepassword_login,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("fill", "a 1Password login"),
    status="signing_in",
    in_a_run=InARun(progress=True),
    effects=Effects(
        auto_review=AsItRuns("types approved 1Password login values directly into the browser page")
    ),
)
