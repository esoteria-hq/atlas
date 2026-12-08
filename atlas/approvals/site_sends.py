"""A send on a website, parked on the cloud computer until the user's yes
(docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md)."""

import logging
import re
import sqlite3
from typing import cast
from urllib.parse import urlsplit

from atlas.approvals.approval_authority import CardRefused, already_decided, waiting_card
from atlas.approvals.card_endings import finish
from atlas.connections.reach import Using
from atlas.integrations.cloud_computer import Asker, CloudComputerError, NoAnswer, Parked
from atlas.store import action_reviews, step_reconciliation, tasks
from atlas.store import approvals as cards
from atlas.store.approvals import Card, JsonObject
from atlas.store.screen_hand_overs import DOING_IT_YOURSELF

logger = logging.getLogger(__name__)

UNKNOWN_ON_SITE = "Atlas can't tell whether it went: check the site before trying again."


def propose_browser_send(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    parked: Parked,
    summary: str,
    now: float,
    site: str = "",
) -> Card:
    """The card belongs to no connection, and its account is the site's host. `site` is kept
    only when the page is on it (`site_name`)."""
    return cards.create_card(
        database,
        session_id=session_id,
        tool_call_id=tool_call_id,
        connection_id=None,
        account=urlsplit(parked.url).hostname or parked.url,
        kind="browser.send",
        payload={
            "parked_id": parked.parked_id,
            "url": parked.url,
            "site": site_name(site, parked.url),
            "title": parked.title,
            "button": parked.button,
            "total": parked.total,
            "fields": [
                {"label": field.label, "value": field.value, "one_line": field.one_line}
                for field in parked.fields
            ],
        },
        summary=summary,
        now=now,
        picture=parked.picture,
    )


def browser_of(database: sqlite3.Connection, card: Card) -> tasks.Task | None:
    """The task that parked `card`'s page, or that Subagent's parent for a Subagent's card; None
    when no task parked it."""
    parked_by = action_reviews.task_for(database, card.id)
    return tasks.browser_owner(database, parked_by) if parked_by else None


def site_name(given: str, url: str) -> str:
    """`given` when the page's host is on it, else the host itself, so the name never says the
    page is somewhere it isn't."""
    host = (urlsplit(url).hostname or url).removeprefix("www.")
    squeezed = re.sub(r"[^a-z0-9]", "", given.lower())
    if squeezed and squeezed in host.split(".")[:-1]:
        return " ".join(given.split())
    return host


def set_aside_for_rep(database: sqlite3.Connection, card_id: str, *, now: float) -> Card:
    """Raises CardRefused for a card that isn't a website send, or one no longer waiting."""
    card = waiting_card(database, card_id)
    if card.kind != "browser.send":
        raise CardRefused("Only a page on a website can be sent by the user themselves.")
    dismissed = cards.dismiss(database, card_id, now=now, by="pressed", problem=DOING_IT_YOURSELF)
    if dismissed is None:
        raise already_decided(database, card_id)
    return dismissed


async def show_to_rep(card: Card, using: Using) -> None:
    """Raises CloudComputerError."""
    if using.cloud_computer is None:
        raise CloudComputerError("This profile has no cloud computer any more.")
    held_by = browser_of(using.database, card)
    await using.cloud_computer.parked.show(
        str(card.payload["parked_id"]), task_id=held_by.id if held_by else None
    )


async def look_for_sent(card: Card, using: Using) -> bool:
    """Opens and reads the page, never clicks. True when the words were found and the card is
    now sent; otherwise nothing changes. Never raises."""
    if card.kind != "browser.send" or card.status != "unknown" or using.cloud_computer is None:
        return False
    task = action_reviews.task_for(using.database, card.id)
    held_by = browser_of(using.database, card)
    words = _sent_words(card)
    if task is None or held_by is None or words is None:
        return False
    url = str(card.payload["url"])
    try:
        page = await using.cloud_computer.navigate(
            url,
            Asker(
                held_by.session_id,
                held_by.trigger,
                held_by.id,
                held_by.epoch,
                browser_only=held_by.id != task.id,
            ),
        )
    except CloudComputerError as error:
        logger.info("couldn't look for a website send: %s", error)
        return False
    finally:
        await using.cloud_computer.release(held_by.session_id)
    if words not in _shown_words(page.snapshot):
        return False
    now = using.clock().timestamp()
    receipt = f"Atlas reopened {url} and found the message there."
    if not step_reconciliation.resolve_step(
        using.database, task.id, card.tool_call_id, "completed", receipt, now=now, by="atlas"
    ):
        return False
    action_reviews.resolve(
        using.database, task.id, card.tool_call_id, "completed", receipt, by="atlas"
    )
    tasks.continue_task(using.database, task.id, now=now)
    return True


_FEWEST_WORDS_LOOKED_FOR = 20


def _sent_words(card: Card) -> str | None:
    fields = cast(list[JsonObject], card.payload.get("fields") or [])
    longest = max((_plain(str(each.get("value", ""))) for each in fields), key=len, default="")
    return longest if len(longest) >= _FEWEST_WORDS_LOOKED_FOR else None


def _plain(words: str) -> str:
    return " ".join(words.split()).casefold()


_TYPED_IN = ("<input", "<textarea", "contenteditable")


def _shown_words(snapshot: str) -> str:
    return _plain(
        "\n".join(line for line in snapshot.splitlines() if not any(t in line for t in _TYPED_IN))
    )


async def send_on_site(card: Card, using: Using) -> Card:
    """Clicks only after the cloud computer checks the parked page still says what the card
    shows."""
    if using.cloud_computer is None:
        problem = "This profile has no cloud computer any more, so nothing was sent."
        return finish(card, using, "failed", problem=problem)
    held_by = browser_of(using.database, card)
    try:
        sent = await using.cloud_computer.parked.send(
            str(card.payload["parked_id"]),
            card.reworded_fields(),
            task_id=held_by.id if held_by else None,
            run=held_by.session_id if held_by and using.in_its_run else None,
        )
    except NoAnswer as error:
        logger.warning("sending a parked page ended unknown: %s", error)
        return finish(card, using, "unknown", problem=UNKNOWN_ON_SITE)
    except CloudComputerError as error:
        return finish(card, using, "failed", problem=f"{error} Nothing was sent.")
    match sent.outcome:
        case "sent":
            return finish(card, using, "sent")
        case "changed":
            yourself = f"open the Screen to check it and press {card.payload['button']} yourself"
            return finish(card, using, "failed", problem=f"{sent.detail}: {yourself}.")
        case "expired":
            return finish(card, using, "failed", problem=sent.detail)
        case "unknown":
            logger.info("a parked send ended unknown: %s", sent.detail)
            return finish(card, using, "unknown", problem=UNKNOWN_ON_SITE)
