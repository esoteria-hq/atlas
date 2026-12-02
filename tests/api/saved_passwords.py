"""The password the Vault keeps for a login, read as a fill reads it: no engine method answers one,
so a test checks what was saved from the store."""

from contextlib import closing

from atlas.store import vault
from atlas.store.db import connect


def saved_password(entry_id: str) -> str:
    with closing(connect()) as database:
        return vault.login(database, entry_id).password.get_secret_value()
