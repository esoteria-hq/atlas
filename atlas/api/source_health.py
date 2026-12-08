"""What one source's health check reports to `source.list`: its state, why, when it last
observed a change, and how many observed changes wait for admission."""

from typing import NamedTuple

from atlas.api.contracts.sources import SourceState


class Health(NamedTuple):
    state: SourceState
    reason: str
    observed: float | None
    pending: int = 0


# Why a Google or Microsoft read stopped when what Atlas may read there changed: the account's
# permissions, what the user chose for Atlas to watch, or Atlas's switch for acting on its own.
ACCESS_CHANGED = "What Atlas may read here changed, so it stopped reading until it checks again."
# An app that never tells Atlas of a change.
READ_WHILE_WORKING = "This doesn't tell Atlas of changes; Atlas reads it while it works."
_EARLIER = (
    " Atlas notices what changes from when it started listening, and searches older things "
    "when it needs them."
)


def told(product: str) -> str:
    """A product that tells Atlas of each change as it happens."""
    if product in {"Gmail", "Outlook"}:
        return f"{product} tells Atlas about new mail as it arrives." + _EARLIER
    return f"{product} tells Atlas about changes as they happen." + _EARLIER


def meanwhile(what: str) -> str:
    """How Atlas sees `what`, a product set up to tell it of changes, while nothing does: the
    engine's start reads it (`source_catch_up`), and Atlas reads it as it works. Rounds never go
    over an app that tells Atlas of changes (`round_messages`), so they aren't said."""
    return f"Atlas reads {what} when it starts and while it works."


def not_told(product: str) -> str:
    """A product set up with Atlas whose app tells it of no change."""
    return f"{product} doesn't tell Atlas of changes, so " + meanwhile("it")


def not_set_up(product: str, *, polled: bool = False) -> str:
    """A product nothing was set up to tell Atlas of a change in (a run on the user's own
    computer): mail is always read on a timer, Calendar/Drive/OneDrive are read on a timer when
    no push bindings exist for the account, and other products are looked at on rounds or while
    Atlas works."""
    if product in {"Gmail", "Outlook"}:
        return (
            f"{product} doesn't tell Atlas of new mail here, so Atlas checks it every few minutes."
        )
    if polled and product in {"Calendar", "Drive", "OneDrive"}:
        return (
            f"{product} doesn't tell Atlas of changes here, so Atlas checks it every few minutes."
        )
    return (
        f"{product} doesn't tell Atlas of changes here, so Atlas looks at it only while it works."
    )


def first_read(product: str) -> str:
    return f"Atlas hasn't finished its first read of {product} yet."


def stopped(who: str, about: str, what: str) -> str:
    """`who` stopped telling Atlas about `about`, and Atlas is asking it to start again; meanwhile
    it reads `what` as it goes."""
    return (
        f"{who} stopped telling Atlas about {about}. Atlas is asking it to start again; until it"
        " does, " + meanwhile(what)
    )


def unread(product: str, why: str | None) -> str:
    """A product Google tells Atlas about that Atlas hasn't read successfully for an hour, with
    the provider's words for its last failure when there was one (`quiet_sources`)."""
    if why:
        return f"Atlas hasn't read {product} for over an hour: {why}"
    return f"Atlas hasn't read {product} for over an hour; it keeps trying."


def couldnt_reach(product: str, why: str) -> str:
    """A read of `product` that failed: a plain line first, then the provider's own words."""
    return f"Atlas couldn't reach {product}: {why}"
