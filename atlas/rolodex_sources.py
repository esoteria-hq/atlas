"""The Rolodex's sources: which of the user's connections its readings read, and how. Mail and
calendar (Google, Microsoft) and a CRM (an app on the CRM shelf) are read back when connected,
then hourly when something is new; Slack only once a day, never before the day it was connected
(docs/adr/2026-10-30-the-rolodex-is-read-hourly-when-something-is-new.md); every other app
only when chat, Compose or a routine needs it
(docs/adr/2026-10-24-the-rolodex-reads-a-fixed-list-of-sources.md). Glances, which aren't a
connection, are read hourly too, by a reading of their own
(docs/adr/2026-11-05-both-hourly-jobs-read-glances.md)."""

from typing import Literal

from atlas.sales_apps import discoverable_app

type HowRead = Literal["read_back", "from_connecting"]

_MAIL_AND_CALENDAR = frozenset({"google", "microsoft"})
# Slack's history is read too slowly for an app outside its Marketplace to read years of it, and
# its terms forbid keeping copies of messages.
_FROM_CONNECTING = frozenset({"slack"})


def how_read(provider: str) -> HowRead | None:
    """How the Rolodex reads a connection with this provider; None when it never does."""
    if provider in _MAIL_AND_CALENDAR or is_crm(provider):
        return "read_back"
    if provider in _FROM_CONNECTING:
        return "from_connecting"
    return None


def from_envelopes(provider: str) -> bool:
    """Whether a connection's people come from the envelopes of its mail and calendar, which
    code reads into the Rolodex's list of people (`api.rolodex_envelopes`), rather than from
    what a reading finds in it."""
    return provider in _MAIL_AND_CALENDAR


def is_crm(provider: str) -> bool:
    app = discoverable_app(provider)
    return app is not None and app.shelf == "crm"
