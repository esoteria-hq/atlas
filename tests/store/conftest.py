"""The profile's database for the store tests, with Maya's Gmail connected."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store.connections import save_connection
from atlas.store.db import connect


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        save_connection(
            database, provider="google", address="maya@northwind.io", name="Maya", scopes=(), now=0
        )
        yield database
