"""The desktop's timings (`desktop.beats`), kept for the Traces of the runs they belong to."""

from typing import TYPE_CHECKING

from atlas.api.contracts.desktop_beats import DesktopBeatsParams, DesktopBeatsResult
from atlas.api.contracts.registry_desktop import DESKTOP_BEATS
from atlas.api.method_answers import answered_by
from atlas.store import desktop_beats

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def beats(connection: "RpcConnection", params: DesktopBeatsParams) -> DesktopBeatsResult:
    desktop_beats.keep(
        connection.database,
        [
            desktop_beats.Beat(beat.kind, beat.at, beat.session_id, beat.detail)
            for beat in params.beats
        ],
    )
    return DesktopBeatsResult(kept=len(params.beats))


DESKTOP_ANSWERS = (answered_by(DESKTOP_BEATS, beats),)
