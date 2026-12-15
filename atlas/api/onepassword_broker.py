"""Zero-shared-vault @1Password RPC handlers, lease granting, events, and waiting resumption."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from collections.abc import Set as AbstractSet
from typing import TYPE_CHECKING

from pydantic import SecretStr

from atlas.api import sign_in_answers
from atlas.api.contracts.onepassword import (
    OnePasswordApprovedCredential,
    OnePasswordApproveLoginParams,
    OnePasswordConnectParams,
    OnePasswordDeclineLoginParams,
    OnePasswordDeviceDetectedParams,
    OnePasswordDisconnectParams,
    OnePasswordListRequestsParams,
    OnePasswordListRequestsResult,
    OnePasswordLoginCardView,
    OnePasswordLoginRequestPayload,
    OnePasswordRequestedLogin,
    OnePasswordRequestResult,
    OnePasswordRetryFillParams,
    OnePasswordSetPreferenceParams,
    OnePasswordStatusParams,
    OnePasswordStatusPayload,
    OnePasswordStatusView,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.approvals import onepassword_leases
from atlas.approvals.onepassword_leases import SecretParts, normalize_origin
from atlas.integrations import onepassword_provider
from atlas.integrations.onepassword_provider import ConnectDetails
from atlas.integrations.tokens import CredentialsShut
from atlas.store import onepassword_broker as store
from atlas.tools.onepassword_broker import show_requests_with

if TYPE_CHECKING:
    from atlas.api.live_sessions import LiveSessions
    from atlas.api.task_methods import TaskConnection
    from atlas.api.ws import RpcConnection


def publishing(sessions: LiveSessions) -> None:
    """Publish live `onepassword.login_request` updates from tool fill state changes."""

    def on_request(request: store.OnePasswordLoginRequest) -> None:
        sessions.publish(
            request.session_id, OnePasswordLoginRequestPayload(request=card_view(request))
        )

    show_requests_with(on_request)


def status_view(now: float) -> OnePasswordStatusView:
    """Build the non-secret `OnePasswordStatusView` from sealed state and active leases."""
    state = onepassword_provider.load_state()
    return _status_from_state(state, now=now)


def _status_from_state(
    state: onepassword_provider.OnePasswordConnectionState, *, now: float
) -> OnePasswordStatusView:
    return OnePasswordStatusView(
        connected=state.connected,
        mode=state.mode,
        account_label=state.account_label,
        app_version=state.app_version,
        auto_fill=state.auto_fill,
        active_leases=onepassword_leases.active_count(now),
        detected_on_device=state.detected_on_device,
        detected_platform=state.detected_platform,
        pairing_error=state.pairing_error,
    )


def card_view(request: store.OnePasswordLoginRequest) -> OnePasswordLoginCardView:
    """Project a stored 1Password request row into its wire representation."""
    return OnePasswordLoginCardView(
        id=request.id,
        session_id=request.session_id,
        task_id=request.task_id,
        tool_call_id=request.tool_call_id,
        goal=request.goal,
        reason=request.reason,
        logins=[
            OnePasswordRequestedLogin(
                site=login.site,
                origin=login.origin,
                label=login.label,
                parts=list(login.parts),
            )
            for login in request.logins
        ],
        status=request.status,
        expires_at=request.expires_at,
        error_code=request.error_code,
        error_message=request.error_message,
        created_at=request.created_at,
        updated_at=request.updated_at,
    )


def asked_payload_by(
    database: sqlite3.Connection,
) -> Callable[[str, str], OnePasswordLoginRequestPayload | None]:
    """Lookup callback returning a card payload after `RequestOnePasswordLogins` runs."""

    def find(session_id: str, call_id: str) -> OnePasswordLoginRequestPayload | None:
        request = store.of_call(database, session_id, call_id)
        return OnePasswordLoginRequestPayload(request=card_view(request)) if request else None

    return find


def end_waiting(
    connection: TaskConnection,
    session_id: str,
    *,
    task_ids: AbstractSet[str] | None = None,
) -> None:
    """End pending 1Password requests for stopped/superseded work and clear session leases."""
    now = connection.accounts.clock().timestamp()
    ended = store.end_waiting_requests(connection.database, session_id, now=now, task_ids=task_ids)
    onepassword_leases.revoke_session(session_id)
    for item in ended:
        connection.sessions.publish(
            session_id, OnePasswordLoginRequestPayload(request=card_view(item))
        )
    if ended:
        connection.sessions.tell_every_client(OnePasswordStatusPayload(status=status_view(now)))


async def status(
    connection: RpcConnection, _params: OnePasswordStatusParams
) -> OnePasswordStatusView:
    """Return current 1Password connection status, detection flags, and active lease count."""
    return status_view(connection.now())


async def connect(
    connection: RpcConnection, params: OnePasswordConnectParams
) -> OnePasswordStatusView:
    """Connect or update 1Password pairing, storing metadata/token sealed on disk."""
    now = connection.now()
    token = params.pairing_token.get_secret_value() if params.pairing_token is not None else None
    try:
        state = await onepassword_provider.connect(
            mode=params.mode,
            now=now,
            details=ConnectDetails(
                account_label=params.account_label,
                app_version=params.app_version,
                pairing_token=token,
                auto_fill=params.auto_fill,
            ),
        )
    except CredentialsShut as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    view = _status_from_state(state, now=now)
    connection.sessions.tell_every_client(OnePasswordStatusPayload(status=view))
    return view


async def disconnect(
    connection: RpcConnection, _params: OnePasswordDisconnectParams
) -> OnePasswordStatusView:
    """Idempotently disconnect 1Password, clear local sealed state, and revoke active leases."""
    now = connection.now()
    state = await onepassword_provider.disconnect(now=now)
    onepassword_leases.revoke_all()
    view = _status_from_state(state, now=now)
    connection.sessions.tell_every_client(OnePasswordStatusPayload(status=view))
    return view


async def set_preference(
    connection: RpcConnection, params: OnePasswordSetPreferenceParams
) -> OnePasswordStatusView:
    """Update explicit 1Password auto-fill preference and notify connected clients."""
    now = connection.now()
    try:
        state = await onepassword_provider.set_preference(auto_fill=params.auto_fill, now=now)
    except CredentialsShut as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    view = _status_from_state(state, now=now)
    connection.sessions.tell_every_client(OnePasswordStatusPayload(status=view))
    return view


async def device_detected(
    connection: RpcConnection, params: OnePasswordDeviceDetectedParams
) -> OnePasswordStatusView:
    """Record desktop 1Password app/CLI presence for the current host profile."""
    now = connection.now()
    try:
        state = await onepassword_provider.record_device_detection(
            detected=params.detected,
            platform=params.platform,
            app_version=params.app_version,
            now=now,
        )
    except CredentialsShut as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    view = _status_from_state(state, now=now)
    connection.sessions.tell_every_client(OnePasswordStatusPayload(status=view))
    return view


async def list_requests(
    connection: RpcConnection, params: OnePasswordListRequestsParams
) -> OnePasswordListRequestsResult:
    """List brokered 1Password login request cards (optionally filtered by session)."""
    items = store.list_requests(connection.database, session_id=params.session_id)
    return OnePasswordListRequestsResult(requests=[card_view(item) for item in items])


def _extract_secret(value: SecretStr | None) -> str | None:
    if value is None:
        return None
    raw = value.get_secret_value()
    return raw if raw != "" else None


def _validated_credentials(
    request: store.OnePasswordLoginRequest,
    credentials: list[OnePasswordApprovedCredential],
) -> dict[str, tuple[str | None, str | None, str | None]]:
    allowed_origins = {normalize_origin(login.origin) for login in request.logins}
    extracted: dict[str, tuple[str | None, str | None, str | None]] = {}
    for entry in credentials:
        origin = normalize_origin(entry.origin)
        if origin not in allowed_origins:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                f"Origin {entry.origin!r} is not part of this 1Password request.",
            )
        if origin in extracted:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                f"Duplicate login entry supplied for {entry.origin!r}.",
            )
        username = _extract_secret(entry.username)
        password = _extract_secret(entry.password)
        totp = _extract_secret(entry.totp)
        if username is None and password is None and totp is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                f"Login entry for {entry.origin!r} contains no approved parts.",
            )
        extracted[origin] = (username, password, totp)
    return extracted


def _resume_waiting_task(
    connection: RpcConnection,
    request: store.OnePasswordLoginRequest,
    *,
    shown: str,
    told: str,
    now: float,
) -> None:
    if request.task_id is None:
        return
    waiting = sign_in_answers.waiting_on(connection.database, request.task_id, request.tool_call_id)
    if waiting is None:
        return
    sign_in_answers.carry_on(
        connection,
        request.session_id,
        waiting,
        request.tool_call_id,
        shown,
        told,
        now,
    )


async def approve_login(
    connection: RpcConnection, params: OnePasswordApproveLoginParams
) -> OnePasswordRequestResult:
    """Approve a pending 1Password login card, grant 10-min memory leases, and resume work."""
    now = connection.now()
    req = store.find_request(connection.database, params.request_id)
    if req is None or req.status != "pending":
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "No pending 1Password login request matches that id.",
        )
    if req.expires_at <= now:
        expired = store.mark_expired(connection.database, req.id, now=now)
        if expired is not None:
            connection.sessions.publish(
                req.session_id, OnePasswordLoginRequestPayload(request=card_view(expired))
            )
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "This 1Password login request expired after 10 minutes.",
        )
    approved_parts = _validated_credentials(req, params.credentials)
    for origin, (username, password, totp) in approved_parts.items():
        onepassword_leases.grant(
            request_id=req.id,
            session_id=req.session_id,
            origin=origin,
            now=now,
            secrets=SecretParts(username=username, password=password, totp=totp),
        )
    updated = store.approve_request(connection.database, req.id, now=now)
    if updated is None:
        onepassword_leases.revoke_request(req.id)
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "That 1Password login request is no longer pending.",
        )
    view = card_view(updated)
    session = connection.sessions.open(req.session_id)
    session.publish(OnePasswordLoginRequestPayload(request=view))
    connection.sessions.tell_every_client(OnePasswordStatusPayload(status=status_view(now)))
    _resume_waiting_task(
        connection,
        updated,
        shown="Approved in 1Password.",
        told=(
            f"The user approved 1Password request {updated.id!r}. Call FillOnePasswordLogin with "
            f"request_id={updated.id!r} for the approved origin(s); credentials remain only in "
            "memory for 10 minutes and you will never see them."
        ),
        now=now,
    )
    return OnePasswordRequestResult(request=view)


async def decline_login(
    connection: RpcConnection, params: OnePasswordDeclineLoginParams
) -> OnePasswordRequestResult:
    """Decline a pending 1Password login card, optionally suggesting login form fallback."""
    now = connection.now()
    req = store.find_request(connection.database, params.request_id)
    if req is None or req.status != "pending":
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "No pending 1Password login request matches that id.",
        )
    updated = store.decline_request(connection.database, req.id, now=now)
    if updated is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "That 1Password login request is no longer pending.",
        )
    view = card_view(updated)
    session = connection.sessions.open(req.session_id)
    session.publish(OnePasswordLoginRequestPayload(request=view))
    if params.fallback_to_form:
        shown = "Use login form instead."
        told = (
            "The user declined 1Password fill and asked to enter credentials via the login form. "
            "Call RequestUserForm if credentials are still needed, or ask how to proceed."
        )
    else:
        shown = "Declined 1Password login."
        told = (
            "The user declined the 1Password login request. Do not fill this login; let the user "
            "know and ask how they want to proceed."
        )
    _resume_waiting_task(connection, updated, shown=shown, told=told, now=now)
    return OnePasswordRequestResult(request=view)


async def retry_fill(
    connection: RpcConnection, params: OnePasswordRetryFillParams
) -> OnePasswordRequestResult:
    """Clear a transient `extension_sleeping` failure so the 1Password fill can retry cleanly."""
    now = connection.now()
    req = store.find_request(connection.database, params.request_id)
    if req is None or req.status != "failed":
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "No failed 1Password login request matches that id.",
        )
    retried = store.retry_fill(connection.database, req.id, now=now)
    if retried is None:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "That 1Password login request cannot be retried right now.",
        )
    if req.expires_at <= now:
        onepassword_leases.revoke_request(req.id)
        expired = store.mark_expired(connection.database, req.id, now=now)
        if expired is not None:
            connection.sessions.publish(
                req.session_id, OnePasswordLoginRequestPayload(request=card_view(expired))
            )
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "This 1Password login approval expired after 10 minutes.",
        )
    view = card_view(retried)
    connection.sessions.open(req.session_id).publish(OnePasswordLoginRequestPayload(request=view))
    return OnePasswordRequestResult(request=view)


ONEPASSWORD_ANSWERS = (
    rpc("onepassword.status", status, "Read 1Password connection status and active leases."),
    rpc("onepassword.connect", connect, "Pair or reconnect 1Password without migrating Vault."),
    rpc("onepassword.disconnect", disconnect, "Clear 1Password pairing and revoke active leases."),
    rpc("onepassword.set_preference", set_preference, "Toggle 1Password auto-fill preference."),
    rpc(
        "onepassword.device_detected",
        device_detected,
        "Record desktop 1Password app/CLI presence detected by the client.",
    ),
    rpc(
        "onepassword.list_requests",
        list_requests,
        "List zero-shared-vault 1Password brokered login request cards.",
    ),
    rpc(
        "onepassword.approve_login",
        approve_login,
        "Approve a pending 1Password login card into a 10-minute memory-only lease.",
    ),
    rpc(
        "onepassword.decline_login",
        decline_login,
        "Decline a pending 1Password login card, optionally requesting a manual form fallback.",
    ),
    rpc(
        "onepassword.retry_fill",
        retry_fill,
        "Clear a transient extension-sleeping failure on an approved 1Password request.",
    ),
)
