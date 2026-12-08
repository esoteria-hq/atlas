"""Glances sent by the desktop (`desktop.glances`): the text of the Mac's front window, read as the
user moved to another app, window or page, kept by the user's day on their server
(docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md)."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.request_keys import Keyed

# The most a Glance's text holds: above the helper's own cap on a front window's text
# (desktop/native/contract.md), so a read the helper made is never refused here.
MOST_TEXT_CHARS = 50_000
# The most Glances one batch carries: an outbox held through a long time offline goes in several,
# each well inside a WebSocket message (50 × 50,000 characters).
MOST_IN_A_BATCH = 50
# The longest a Glance's app name, bundle id, title and address may be.
LONGEST_GLANCE_APP = 200
LONGEST_GLANCE_BUNDLE_ID = 300
LONGEST_GLANCE_TITLE = 1_000
LONGEST_GLANCE_URL = 4_096


class Glance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description="Made on the Mac, so a Glance sent again is kept once.",
        ),
    ]
    taken_at: float = Field(description="When it was read, in Unix seconds on the user's Mac.")
    app: Annotated[
        str,
        Field(
            max_length=LONGEST_GLANCE_APP,
            description='The app as the Mac names it ("Dia", "WhatsApp"), and its bundle id.',
        ),
    ]
    bundle_id: Annotated[str, Field(max_length=LONGEST_GLANCE_BUNDLE_ID)]
    title: Annotated[str, Field(max_length=LONGEST_GLANCE_TITLE, description="The window's title.")]
    url: Annotated[str, Field(max_length=LONGEST_GLANCE_URL)] | None = Field(
        description="The page's address, for a browser that gives it; null otherwise."
    )
    text: Annotated[
        str,
        Field(
            max_length=MOST_TEXT_CHARS, description="The window's visible text, never a picture."
        ),
    ]


class DesktopGlancesParams(Keyed):
    model_config = ConfigDict(extra="forbid")
    device_id: Annotated[
        str,
        Field(
            min_length=1,
            max_length=128,
            description="The Device sending them, as its hello on the device line names it.",
        ),
    ]
    glances: list[Glance] = Field(max_length=MOST_IN_A_BATCH, description="Oldest first.")


class DesktopGlancesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kept: int = Field(
        description=(
            "How many were new; those already kept (sent again) count none. Every Glance "
            "of an answered batch is kept, so the desktop may let them all go."
        )
    )


class DesktopGlancesClearParams(Keyed):
    """Delete every stored Glance and its index entries."""

    model_config = ConfigDict(extra="forbid")


class DesktopGlancesClearResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cleared: int = Field(description="How many Glances were deleted.")
