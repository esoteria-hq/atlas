"""Red-first test for P1.4: own_app_handlers.save catches CredentialsShut as INVALID_PARAMS."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any, cast

import pytest

from atlas.api import own_app_handlers
from atlas.api.contracts.connectors import OwnAppSaveParams
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.integrations import tokens
from atlas.store.db import connect


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_p1_4_own_app_save_maps_credentials_shut_to_invalid_params(
    database: sqlite3.Connection,
) -> None:
    class _Steps:
        token = None

    class _Providers:
        def own_app_steps(self, _provider: str) -> Any:
            return _Steps()

        async def save_own_app(self, _own: Any) -> None:
            raise tokens.CredentialsShut("Your Vault key is missing.")

    class _Accounts:
        providers = _Providers()

    class _Connection:
        accounts = _Accounts()

        def __init__(self, db: sqlite3.Connection) -> None:
            self.database = db

    params = OwnAppSaveParams(provider="linear", client_id="cid-123", client_secret="sec-456")
    with pytest.raises(RpcError) as exc_info:
        asyncio.run(own_app_handlers.save(cast(Any, _Connection(database)), params))
    assert exc_info.value.code == RpcErrorCode.INVALID_PARAMS
    assert "Vault's key" in exc_info.value.message
