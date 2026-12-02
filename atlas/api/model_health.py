"""model.health: the problem held work waits on, once raised, for the health line (model_holds)."""

import sqlite3
from typing import TYPE_CHECKING

from atlas.api.contracts.model_health import ModelHealthParams, ModelHealthResult
from atlas.api.contracts.registry_connections import MODEL_HEALTH
from atlas.api.method_answers import answered_by
from atlas.store import model_holds, model_keys

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def health(connection: "RpcConnection", _params: ModelHealthParams) -> ModelHealthResult:
    return reported(connection.database, atlas_key=connection.agent.atlas_key)


def reported(database: sqlite3.Connection, *, atlas_key: bool) -> ModelHealthResult:
    """The problem once raised (`model_holds.raised`); none while it is untold or the model
    works. `atlas_key`: the key file holds Atlas's key (`model_keys.atlas_stands_in`)."""
    found = model_holds.raised(database)
    allowance_used = found is not None and found.allowance_used
    yours = not allowance_used and model_keys.held_on_users_key(database, atlas_key=atlas_key)
    return ModelHealthResult(
        problem=found.words if found else None,
        since=found.since if found else None,
        allowance_used=allowance_used,
        # A used-up Model allowance is only ever on Atlas's key, and starting a Plan lifts it.
        fix="yours" if yours else "ours",
    )


MODEL_HEALTH_ANSWERS = (answered_by(MODEL_HEALTH, health),)
