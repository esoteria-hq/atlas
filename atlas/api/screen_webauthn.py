"""WebAuthn hardware security-key multi-account selection and bounded no-key timeout RPC."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.computer import WebAuthnSelectParams, WebAuthnSelectResult
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import task_directions, tasks

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def webauthn_select(
    connection: RpcConnection, params: WebAuthnSelectParams
) -> WebAuthnSelectResult:
    """Record the user's chosen hardware security-key account or clean timeout/cancel fallback."""
    if params.status == "selected" and not params.credential_id:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Choose a passkey account before continuing.",
        )

    current = tasks.current(connection.database, params.session_id)
    now = connection.now()
    if params.status == "selected":
        message = f"Selected security key account ({params.credential_id})."
        direction = (
            f"The user selected hardware security key credential `{params.credential_id}` "
            f"for challenge `{params.challenge_id}`."
        )
    elif params.status == "no_key_timeout":
        message = "No security key detected. Try again or sign in another way."
        direction = (
            f"Hardware security key wait for challenge `{params.challenge_id}` timed out with no "
            "key plugged in; offer an alternate sign-in method."
        )
    else:
        message = "Security key sign-in cancelled."
        direction = (
            f"The user cancelled hardware security key selection for challenge "
            f"`{params.challenge_id}`."
        )

    if current is not None:
        task_directions.add_authority(
            connection.database,
            tasks.root(connection.database, current).id,
            direction,
            now=now,
        )

    return WebAuthnSelectResult(
        status=params.status,
        credential_id=params.credential_id if params.status == "selected" else None,
        message=message,
    )


SCREEN_WEBAUTHN_ANSWERS = (
    rpc(
        "screen.webauthn_select",
        webauthn_select,
        "Submit a chosen hardware security-key account or bounded no-key timeout fallback.",
    ),
)
