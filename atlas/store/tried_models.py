"""What Save's latest try of each provider's model found: whether the model ran a chat's call with
a tool, or the provider said the model itself can't. Only those two outcomes are kept; a refusal of
the key, the account, the free tier or the moment says nothing about the model. Settings ›
Language's list reads them before its name rules, so a model refused once isn't offered again and
one a name rule would leave out that ran is
(docs/adr/2026-12-05-the-model-choice-lists-what-the-users-key-can-run.md)."""

import sqlite3

from atlas.model_providers import ProviderName
from atlas.store.db import transaction


def remember(
    database: sqlite3.Connection, provider: ProviderName, model: str, *, runs: bool, now: float
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO tried_models(provider, model, runs, tried_at) VALUES(?, ?, ?, ?)"
            " ON CONFLICT(provider, model) DO UPDATE SET runs = excluded.runs,"
            " tried_at = excluded.tried_at",
            (provider, model, int(runs), now),
        )


def outcomes(database: sqlite3.Connection, provider: ProviderName) -> dict[str, bool]:
    """Each model of `provider` Save has tried, and whether it ran."""
    rows = database.execute(
        "SELECT model, runs FROM tried_models WHERE provider = ?", (provider,)
    ).fetchall()
    return {model: bool(runs) for model, runs in rows}
