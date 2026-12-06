"""Helpers for checking what the desktop's first reads send from a busy profile."""

import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.store.db import connect
from tests.api.rpc import Json, Rpc

KB = 1_000


def sent(answer: Json | list[Json]) -> int:
    """The answer's size in bytes as the engine encodes it on the socket."""
    return len(json.dumps(answer, separators=(",", ":"), ensure_ascii=False).encode())


@pytest.fixture
def database(rpc: Rpc) -> Iterator[Any]:
    with closing(connect()) as database:
        yield database
