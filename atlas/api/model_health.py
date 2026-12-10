"""model.health: the problem held work waits on, once raised, for the health line (model_holds)."""

import sqlite3
from typing import TYPE_CHECKING

from atlas.api.contracts.model_health import (
    ModelHealthParams,
    ModelHealthResult,
    ModelProblemKind,
)
from atlas.api.method_answers import rpc
from atlas.harness import own_model, responses_errors, subscription_choice
from atlas.model_providers import provider
from atlas.store import model_holds, model_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def health(connection: "RpcConnection", _params: ModelHealthParams) -> ModelHealthResult:
    return reported(
        connection.database,
        atlas_key=connection.agent.atlas_key,
        now=connection.accounts.clock().timestamp(),
    )


def reported(
    database: sqlite3.Connection, *, atlas_key: bool, now: float | None = None
) -> ModelHealthResult:
    """The problem once raised (`model_holds.raised`), or a missing/refused AI setup when nothing
    can run yet; none while it is untold or the model works. `atlas_key`: the key file holds
    Atlas's key (`model_keys.atlas_stands_in`)."""
    found = model_holds.raised(database, now=now)
    if found is None:
        if subscription_choice.chosen(database) is None:
            plan = model_keys.plan(database)
            own = model_keys.saved(database)
            used = model_keys.use(plan, own, atlas_key=atlas_key)
            if used == "needs-key":
                words = own_model.NEEDS_KEY if plan == "own-key" else responses_errors.NO_KEY_YET
                return ModelHealthResult(
                    problem=words,
                    since=None,
                    allowance_used=False,
                    fix="yours",
                    kind="no_model",
                    resets_at=None,
                )
            if used == "key-refused" and own is not None:
                chosen = provider(own.provider)
                words = own.refused_said or (
                    own_model.refused_words(chosen)
                    if chosen is not None
                    else "Your saved AI key was refused. Save a working one in Settings › Models."
                )
                return ModelHealthResult(
                    problem=words,
                    since=own.refused_at,
                    allowance_used=False,
                    fix="yours",
                    kind="key_refused",
                    resets_at=None,
                )
        return ModelHealthResult(
            problem=None,
            since=None,
            allowance_used=False,
            fix="yours" if model_keys.held_on_users_key(database, atlas_key=atlas_key) else "ours",
            kind=None,
            resets_at=None,
        )

    kind = _kind(database, found, atlas_key=atlas_key)
    allowance_used = found.allowance_used or kind == "allowance_used"
    yours = not allowance_used and (
        kind in ("subscription_auth", "no_model", "key_refused", "spend_limit")
        or (
            kind == "plan_limit"
            and (
                subscription_choice.chosen(database) is not None
                or model_keys.saved(database) is not None
            )
        )
        or model_keys.held_on_users_key(database, atlas_key=atlas_key)
    )
    return ModelHealthResult(
        problem=found.words,
        since=found.since,
        allowance_used=allowance_used,
        fix="yours" if yours else "ours",
        kind=kind,
        resets_at=found.resets_at if kind in ("plan_limit", "spend_limit") else None,
    )


def _kind(
    database: sqlite3.Connection, found: model_holds.Problem, *, atlas_key: bool
) -> ModelProblemKind:
    if found.kind is not None:
        return found.kind
    if found.allowance_used:
        return "allowance_used"
    if model_keys.held_on_users_key(database, atlas_key=atlas_key):
        return "key_refused" if model_keys.saved(database) is not None else "no_model"
    return "model_error"


MODEL_HEALTH_ANSWERS = (
    rpc(
        "model.health",
        health,
        (
            "Why Atlas's AI model can't be called for anyone right now (its key missing or"
            " refused, its account out of credit), and since when; null while it works. Only a"
            " raised problem is reported: at once when a run the user started met it, else once"
            " a model call failed a minute or more after it was first met. Work waits for it"
            " meanwhile and goes on by itself once it works."
        ),
    ),
)
