"""The name of the Account the user signed in to Atlas with, kept as the gateway last named it
(`bearer.named_account`, `api.sign_in_name`), which names the user until they type their own
(`store.users_name`). A desktop with a local engine and no gateway has none.
docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md"""

import sqlite3


def remember(database: sqlite3.Connection, name: str) -> None:
    """Keep `name`, its spaces collapsed, in place of any before; an empty one changes nothing."""
    name = " ".join(name.split())
    if not name:
        return
    database.execute(
        "INSERT INTO sign_in_name (id, name) VALUES (1, ?)"
        " ON CONFLICT (id) DO UPDATE SET name = excluded.name",
        (name,),
    )


def sign_in_name(database: sqlite3.Connection) -> str | None:
    row = database.execute("SELECT name FROM sign_in_name WHERE id = 1").fetchone()
    return row[0] if row else None
