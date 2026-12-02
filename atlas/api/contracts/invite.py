"""The Account's invite link as the gateway answers it, not the engine.

`GET /account/invite`
(docs/adr/2026-11-25-an-invite-link-gives-a-free-week-that-starts-in-the-app.md). The gateway may
not import `atlas.api`, so it answers plain JSON these models check
(`tests/gateway/test_account_invite.py`)."""

from pydantic import BaseModel, ConfigDict


class InvitedGuest(BaseModel):
    """Someone who joined through the invite link.

    Their name and email as their sign-in gave them (either null when it gave none), when they
    joined, and when their free week started (null until they first sign in to the app or start
    it in the browser). Unix seconds."""

    model_config = ConfigDict(extra="forbid")
    name: str | None
    email: str | None
    joined_at: float
    started_at: float | None


class InviteView(BaseModel):
    """The Account's invite link, its places and who joined through it.

    `link`: the invite link people are given, to open or scan. `phone_page`: the invite's page
    for the user's own phone, to save to its home screen and show the link's QR from (never given
    to guests: its QR is `link`). `places`: how many guests it takes;
    `places_left`: how many more can join. `guests`: the first to join first."""

    model_config = ConfigDict(extra="forbid")
    link: str
    phone_page: str
    places: int
    places_left: int
    guests: list[InvitedGuest]
