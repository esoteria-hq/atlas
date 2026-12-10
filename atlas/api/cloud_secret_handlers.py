"""Settings › Secrets over /ws (ws.HANDLERS takes them from CLOUD_SECRET_ANSWERS): the user's
secrets for the cloud computer's commands, listed by name, saved and deleted
(`store.cloud_secrets`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas.api.contracts.cloud_secrets import (
    SavedSecret,
    SecretDeleteParams,
    SecretDeleteResult,
    SecretListParams,
    SecretListResult,
    SecretSaveParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import cloud_secrets
from atlas.store.cloud_secrets import SecretRefused
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def listing(connection: RpcConnection, _: SecretListParams) -> SecretListResult:
    return SecretListResult(
        secrets=[_view(each) for each in cloud_secrets.listing(connection.database)]
    )


async def save(connection: RpcConnection, params: SecretSaveParams) -> SavedSecret:
    try:
        saved = cloud_secrets.save(
            connection.database,
            params.name,
            params.value,
            now=connection.now(),
        )
    except SecretRefused as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except VaultUnavailable as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    return _view(saved)


async def delete(connection: RpcConnection, params: SecretDeleteParams) -> SecretDeleteResult:
    if not cloud_secrets.delete(connection.database, params.name):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"There's no secret named {params.name}.")
    return SecretDeleteResult(deleted=params.name)


def _view(saved: cloud_secrets.SavedSecret) -> SavedSecret:
    return SavedSecret(name=saved.name, created_at=saved.created_at, updated_at=saved.updated_at)


CLOUD_SECRET_ANSWERS = (
    rpc(
        "secret.list",
        listing,
        ("The names of the user's secrets for the cloud computer's commands, never their values."),
    ),
    rpc(
        "secret.save",
        save,
        ("Save a secret the user typed for the cloud computer's commands, replacing its namesake."),
    ),
    rpc("secret.delete", delete, "Delete a secret: no later command gets it."),
)
