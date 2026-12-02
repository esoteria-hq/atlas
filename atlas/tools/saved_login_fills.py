"""A saved login filled where the user sees it (GLOSSARY: Saved-login row): the row a chat shows
while `browser_fill` types a Vault login or `password_manager` has a manager fill one, Filling…
then Filled or Failed, and what the model is told of a Vault login's ask before it fills a website
it isn't saved for. The rows reach the chat through the one publisher the engine installs
(`show_rows_with`), as they change, mid-call too; a run without one only stores them. The model
reads only the outcome, never a value or the username."""

import asyncio
import sqlite3
from collections.abc import Callable, Sequence
from urllib.parse import urlsplit

from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_private_fill import PrivateFieldFill, PrivateFillReceipt
from atlas.store import saved_login_rows
from atlas.store.saved_login_rows import SavedLoginRow, State
from atlas.tools.toolsets import BROWSER_ASK_USER, REQUEST_USER_FORM
from atlas.web_origins import web_origin

type ShowRow = Callable[[SavedLoginRow], None]

_show: ShowRow | None = None

# What the model is told to do when the user didn't allow a login on a new website.
OTHER_WAYS = (
    f"Offer the Secure Form ({REQUEST_USER_FORM}) for the user to type the login into the page, "
    f"or Take over ({BROWSER_ASK_USER})."
)
# A row that failed with no words from the cloud computer.
_NOT_FOUND = "Atlas couldn't find that field on the page."
STOPPED_FILLING = "Stopped before it finished."


def show_rows_with(show: ShowRow) -> None:
    """Install the one publisher every row change goes through (the engine's chat sessions)."""
    global _show
    _show = show


def show(row: SavedLoginRow) -> None:
    if _show is not None:
        _show(row)


def site_words(origin: str) -> str:
    """An origin as the user reads it: its host ("app.apollo.io"), the scheme kept when not
    https."""
    parts = urlsplit(origin)
    return parts.netloc if parts.scheme == "https" else origin


async def page_origin(computer: CloudComputer, asker: Asker) -> str:
    """The origin of the page in front; "" when it is on no website."""
    tabs = await computer.tabs("list", None, asker)
    return web_origin(next((tab.url for tab in tabs.tabs if tab.current), ""))


async def fill_showing(
    database: sqlite3.Connection,
    row: SavedLoginRow,
    fills: Sequence[PrivateFieldFill],
    computer: CloudComputer,
    asker: Asker,
    now: Callable[[], float],
) -> PrivateFillReceipt:
    """Type `fills` into the page on the row's origin while the filling row shows, then settle it:
    filled when every field was, else failed with the first miss's words. Raises
    CloudComputerError (the row failed with its words); a cancel leaves it failed too."""
    show(row)
    try:
        receipt = await computer.private.fill(fills, origin=row.origin, asker=asker)
    except CloudComputerError as error:
        settle_showing(database, row, "failed", now(), str(error))
        raise
    except asyncio.CancelledError:
        settle_showing(database, row, "failed", now(), STOPPED_FILLING)
        raise
    missed = [each for each in receipt.fields if each.status != "filled"]
    if missed:
        settle_showing(database, row, "failed", now(), missed[0].detail or _NOT_FOUND)
    else:
        settle_showing(database, row, "filled", now())
    return receipt


def settle_showing(
    database: sqlite3.Connection, row: SavedLoginRow, state: State, now: float, reason: str = ""
) -> bool:
    """Settle the row and show it; False, changing nothing, when it was already past that."""
    if not saved_login_rows.settle(database, row.id, state, now, reason=reason):
        return False
    settled = saved_login_rows.find(database, row.id)
    if settled is not None:
        show(settled)
    return True


def asked_words(row: SavedLoginRow) -> str:
    """What the model is told of an ask it made: nothing typed, and its turn is over."""
    saved = ", ".join(site_words(each) for each in row.saved_for)
    return (
        f"The page in front is on {site_words(row.origin)}, which isn't one of this login's sites "
        f"({saved}), so nothing was typed. Atlas asked the user whether to also use the login "
        "there; their answer carries this work on, so stop here."
    )


def declined_words(row: SavedLoginRow) -> str:
    """What the model is told when the user didn't allow a login on a new website."""
    return (
        f"The user didn't allow their {row.title} login on {site_words(row.origin)}: nothing was "
        "typed or saved. Don't fill it there again. " + OTHER_WAYS
    )
