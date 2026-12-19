"""Glances sent by the desktop (`desktop.glances`), kept by the user's day, from a Device whose
Glances switch is on (docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md).

See docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.desktop_glances import (
    DesktopGlancesClearParams,
    DesktopGlancesClearResult,
    DesktopGlancesParams,
    DesktopGlancesResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.forgotten_topics import Topic
from atlas.store import devices, glances, rolodex_forgotten
from atlas.text_security import redact, redact_screen

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

GLANCES = "mac_glances"


async def keep(connection: "RpcConnection", params: DesktopGlancesParams) -> DesktopGlancesResult:
    """Refused, keeping none, unless the Device last said its Glances switch is on; `kept` counts
    the new Glances kept, none on a forgotten topic among them."""
    database = connection.database
    if not any(each.id == params.device_id for each in devices.with_connector(database, GLANCES)):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Glances isn't switched on for this computer.")
    zone = config.rep_timezone() or UTC
    forgotten = [
        Topic(topic) for each in rolodex_forgotten.markers(database) for topic in each.topics
    ]
    sent = [
        glances.NewGlance(
            id=glance.id,
            device_id=params.device_id,
            taken_at=glance.taken_at,
            day=datetime.fromtimestamp(glance.taken_at, zone).date().isoformat(),
            app=glances.normalize_app(glance.app),
            bundle_id=glance.bundle_id,
            title=redact_screen(glance.title),
            url=None if glance.url is None else redact(glance.url),
            text=redact_screen(glance.text),
        )
        for glance in params.glances
    ]
    kept = glances.keep(
        database,
        [
            glance
            for glance in sent
            if not any(glances.mentions(glance, topic.mentioned_in) for topic in forgotten)
        ],
        now=connection.accounts.clock().timestamp(),
    )
    return DesktopGlancesResult(kept=kept)


async def clear(
    connection: "RpcConnection", _: DesktopGlancesClearParams
) -> DesktopGlancesClearResult:
    """Delete every stored Glance and empty its FTS index."""
    database = connection.database
    row = database.execute("SELECT COUNT(*) FROM glances").fetchone()
    cleared = int(row[0]) if row is not None else 0
    glances.forget_all(database)
    return DesktopGlancesClearResult(cleared=cleared)


GLANCE_ANSWERS = (
    rpc(
        "desktop.glances",
        keep,
        (
            "Keep a batch of Glances, the text of the Mac's front window, each once by its id,"
            " by the user's day; refused from a Device whose Glances switch is off."
        ),
    ),
    rpc(
        "desktop.glances_clear",
        clear,
        ("Delete every Glance stored on the server and empty the Glances search index."),
    ),
)
