"""GitHub selection is a user operation; unavailable repositories never gain local authority."""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from atlas.api.contracts.github import (
    GitHubConnectionParams,
    GitHubRepositoriesResult,
    GitHubRepository,
    GitHubSelectParams,
    GitHubSelectResult,
)
from atlas.api.contracts.registry_connections import GITHUB_REPOSITORIES, GITHUB_SELECT
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.connections.github import available
from atlas.connections.github_work import connection as reach_connection
from atlas.connections.reach import NotConnected, Using
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.store import github


class Accounts(Protocol):
    @property
    def providers(self) -> Providers: ...
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> Accounts: ...


async def repositories(
    connection: Connection, params: GitHubConnectionParams
) -> GitHubRepositoriesResult:
    try:
        line = reach_connection(
            Using(connection.database, connection.accounts.providers, connection.accounts.clock),
            params.connection_id,
        )
        choices = await available(line)
    except (NotConnected, ProviderError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return GitHubRepositoriesResult(
        repositories=[
            GitHubRepository.model_validate({k: r[k] for k in GitHubRepository.model_fields})
            for r in choices
        ],
        selected_ids=github.selected(connection.database, params.connection_id),
    )


async def select(connection: Connection, params: GitHubSelectParams) -> GitHubSelectResult:
    choices = await repositories(
        connection, GitHubConnectionParams(connection_id=params.connection_id)
    )
    if not set(params.repository_ids).issubset({r.id for r in choices.repositories}):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Select repositories GitHub currently grants.")
    github.select(connection.database, params.connection_id, params.repository_ids)
    return GitHubSelectResult(accepted=True)


GITHUB_ANSWERS = (
    answered_by(GITHUB_REPOSITORIES, repositories),
    answered_by(GITHUB_SELECT, select),
)
