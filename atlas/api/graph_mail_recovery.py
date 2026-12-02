"""Expired Graph mail positions retain a frozen catch-up window until every page is observed."""

from dataclasses import dataclass, field

from atlas import config
from atlas.api import graph_mail_folders
from atlas.connections.reach import Reach
from atlas.store import source_positions
from atlas.store.db import transaction


@dataclass(frozen=True)
class RecoveryPage:
    marker: str | None
    cursor: str | None
    resources: list[str]
    catchup: tuple[float, float, str] | None = None
    states: dict[str, str] = field(default_factory=dict[str, str])


async def read(reach: Reach, key: str, position: source_positions.Position | None) -> RecoveryPage:
    """The final marker advances only when the caller retains every page resource atomically."""
    marker, cursor = (position.marker, position.cursor) if position else (None, None)
    recovering = bool(position and position.catchup_marker)
    if marker is None and not recovering:
        return RecoveryPage(await graph_mail_folders.marker(reach), None, [])
    changed = (
        await graph_mail_folders.changes(
            reach, marker, cursor=cursor, since=position.last_observed_at or reach.now()
        )
        if marker and position and not recovering
        else None
    )
    if changed is not None:
        return RecoveryPage(
            changed.marker or marker,
            changed.cursor,
            ["me/messages/" + item.provider_id for item in changed.messages],
        )
    if recovering:
        assert position is not None and position.catchup_after is not None
        assert position.catchup_before is not None and position.catchup_marker is not None
        frozen = (position.catchup_after, position.catchup_before, position.catchup_marker)
    else:
        now = reach.now()
        frozen = (
            now - config.proactivity_settings().catchup_days * 86400,
            now,
            await graph_mail_folders.marker(reach),
        )
        cursor = None
        with transaction(reach.using.database):
            source_positions.save(
                reach.using.database,
                reach.connection.id,
                key,
                marker,
                None,
                now,
                again_at=now,
                catchup=frozen,
            )
    page = await graph_mail_folders.page(reach, after=frozen[0], before=frozen[1], cursor=cursor)
    return RecoveryPage(
        frozen[2] if page.cursor is None else marker,
        page.cursor,
        ["me/messages/" + item.provider_id for item in page.messages],
        frozen if page.cursor else None,
    )
