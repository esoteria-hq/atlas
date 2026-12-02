"""Glances sent by the desktop (`desktop.glances`): the text of the Mac's front window, read as the
user moved to another app, window or page, kept by the user's day on their server
(docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md). Refused from a Device whose
`mac_glances` switch is off."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# The most a Glance's text holds: above the helper's own cap on a front window's text
# (desktop/native/contract.md), so a read the helper made is never refused here.
MOST_TEXT_CHARS = 50_000
# The most Glances one batch carries: an outbox held through a long time offline goes in several,
# each well inside a WebSocket message (50 × 50,000 characters).
MOST_IN_A_BATCH = 50


class Glance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Made on the Mac, so a Glance sent again is kept once.
    id: Annotated[str, Field(min_length=1, max_length=128)]
    # When it was read, in Unix seconds on the user's Mac.
    taken_at: float
    # The app as the Mac names it ("Dia", "WhatsApp"), and its bundle id.
    app: Annotated[str, Field(max_length=200)]
    bundle_id: Annotated[str, Field(max_length=300)]
    # The window's title.
    title: Annotated[str, Field(max_length=1_000)]
    # The page's address, for a browser that gives it; null otherwise.
    url: Annotated[str, Field(max_length=4_096)] | None
    # The window's visible text, never a picture.
    text: Annotated[str, Field(max_length=MOST_TEXT_CHARS)]


class DesktopGlancesParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    # The Device sending them, as its hello on the device line names it.
    device_id: Annotated[str, Field(min_length=1, max_length=128)]
    # Oldest first.
    glances: list[Glance] = Field(max_length=MOST_IN_A_BATCH)


class DesktopGlancesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # How many were new; those already kept (sent again) count none. Every Glance of an answered
    # batch is kept, so the desktop may let them all go.
    kept: int
