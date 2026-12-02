"""Pause only the bound owned provider queue and retain its outcome, retrying until it lands.

Stop, Pause, a task's deletion and a check that finds the queue unsafe all pause through here. A
pause refused in the rep's Atlas-supplied workspace never names its supplier.
"""

import json
from dataclasses import replace

import httpx

from atlas.authority import AuthorityChanged
from atlas.connections.reach import Using, reach_bound
from atlas.integrations.errors import ProviderError, may_have_done
from atlas.integrations.url_parts import segment
from atlas.store import campaign_providers
from atlas.store.campaign_lifecycles import CAMPAIGN_CONTROLS, CAMPAIGNS, CampaignControlStatus
from atlas.store.db import transaction
from atlas.supplier_words import unnamed


async def pause(campaign_id: str, using: Using) -> dict[str, object] | None:
    found = campaign_providers.find(using.database, campaign_id)
    if not found or not found["launch_operation_id"]:
        return None
    row = using.database.execute(
        "SELECT revision,status FROM campaigns WHERE id=?", (campaign_id,)
    ).fetchone()
    if row is None or row[1] not in CAMPAIGNS.group("paused_or_stopped"):
        raise ValueError("Only a paused/stopped owned campaign may use the Stop control.")
    revision = row[0]
    existing = using.database.execute(
        "SELECT status,result_json FROM campaign_controls WHERE campaign_id=? AND revision=?",
        (campaign_id, revision),
    ).fetchone()
    if existing and existing[0] == "completed":
        return {
            "campaign_id": campaign_id,
            "status": existing[0],
            "result": json.loads(existing[1]) if existing[1] else None,
            "reused": True,
        }
    # Pausing again is harmless, so a failed, unknown or abandoned pause is simply retried.
    with transaction(using.database):
        using.database.execute(
            "INSERT OR REPLACE INTO campaign_controls VALUES (?,?,?,?,'started',NULL,?)",
            (
                campaign_id,
                revision,
                found["connection_id"],
                found["external_id"],
                using.clock().timestamp(),
            ),
        )
    prior = using.before_request

    def guard() -> None:
        if prior:
            prior()
        current = using.database.execute(
            "SELECT revision,status FROM campaigns WHERE id=?", (campaign_id,)
        ).fetchone()
        if (
            current is None
            or current[0] != revision
            or current[1] not in CAMPAIGNS.group("paused_or_stopped")
        ):
            raise AuthorityChanged("The owned Stop control changed; reconcile its stored receipt.")

    using = replace(using, before_request=guard)
    result: dict[str, object] = {}
    status: CampaignControlStatus = "completed"
    reach = None
    try:
        reach = reach_bound(using, found["connection_id"])
        if reach is None:
            raise ValueError(
                "Selected provider access is unavailable; local Stop remains enforced."
            )
        await reach.instantly().request(
            reach, "POST", "/campaigns/" + segment(found["external_id"]) + "/pause"
        )
        result = {"message": "The provider accepted the owned campaign pause."}
    except (ProviderError, httpx.HTTPError, AuthorityChanged, ValueError) as error:
        status = (
            "uncertain"
            if (
                isinstance(error, (httpx.HTTPError, AuthorityChanged))
                or isinstance(error, ProviderError)
                and may_have_done(error)
            )
            else "failed"
        )
        said = str(error)
        # Atlas's own workspace: its supplier is never named.
        said = unnamed(said) if reach is not None and reach.connection.atlas_supplied else said
        result = {"error": said, "uncertain": status == "uncertain"}
    with transaction(using.database):
        CAMPAIGN_CONTROLS.move(
            using.database,
            campaign_id,
            status,
            sets={"result_json": json.dumps(result)},
            where="revision=?",
            args=(revision,),
        )
    return {"campaign_id": campaign_id, "status": status, "result": result}
