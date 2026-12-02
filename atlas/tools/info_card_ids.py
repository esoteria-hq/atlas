"""Info cards shown by id, Grok Bot's render cards (CARD-TYPES.md section 2b,
~/code/grok-re/system-prompt/cards/CARD-TYPES.md:154-175;
docs/adr/2026-11-07-info-cards-show-by-id.md). A tool that found something (a Hacker News story,
a Reddit post, a feed's entry) registers its card in the chat and tells the model the card's id
(`offer_headlines`); SendToUser lists the id and the card shows under the reply, its fallback line
in the message's words (`sent_message.with_cards`). Ids last their turn (resumed by a Subagent's
report too) and the chat's next `RESTORE_TURNS` turns, each card shows once, at most five a
send, and a message whose words restate a card it lists is refused (`restates`), each as Grok
Bot's `resolveRenderCards` and `renderCardMessageBody` refuse it
(~/code/grok-re/system-prompt/source-ce1748b/grok-bot-harness/src/runner/tools/send-message-tool.ts:298-326,512-519)."""

import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, cast
from urllib.parse import urlsplit

from pydantic import ValidationError

from atlas.store import info_card_ids
from atlas.store.info_card_ids import Card, Registered
from atlas.tools.info_cards import Headline
from atlas.tools.sent_message import fallback_line
from atlas.tools.tool_context import ToolContext
from atlas.tools.toolsets import SEND_TO_USER

# What a result that registered cards tells the model, after Grok Bot's next step
# (`cardNextStep`, sand-eval-runner.cjs:642095).
NEXT_STEP = (
    'Each item with a "card" id is a headline card: to show one, list its id in SendToUser cards '
    "(at most 5); it shows under your reply. Keep your text to a sentence or two on what matters: "
    "don't list or link the items or name three or more of them; each card shows its own title, "
    "source and link. Card ids last this turn and the later turns of this chat, so you can still "
    "show them after a Subagent reports or once the user asks to see one."
)
# How many of the user's turns after its own a card's id lasts: Grok Bot keeps flight cards for
# 12 turns (`FLIGHT_CARD_RESTORE_MAX_TURNS`, `turn-render-cards.ts`, CARD-TYPES.md:165;
# sand-eval-runner.cjs:670917), and its turn resumed by a Subagent's report is the same turn.
RESTORE_TURNS = 12
# What each tool that gives headline cards says in its description: only the run that called it
# shows them, so a news ask fetched with WebFetch or handed to a Subagent ends in links in prose
# (docs/adr/2026-11-07-a-chat-sends-its-news-tools.md).
CALL_IT_YOURSELF = (
    "In a chat, call it yourself for stories the user wants to see, not WebFetch on the same site "
    "or a Subagent: only the stories it finds for you show as cards. Then pick and rank the "
    "stories yourself from what it returns and show them in the same turn; don't hand a ranking "
    "or a pick of the top few to a Subagent, which gets no card ids."
)
# Grok Bot's refusals (send-message-tool.ts:298-305), in Atlas's words.
UNAVAILABLE = (
    "cards are not available here, so nothing was sent. Send again without cards, with the "
    "answer in content."
)
RESTATED = (
    "content restates what a card in cards already shows (one of its lines, a link it shows, a "
    "list line naming one of its items, or three or more of its names), so nothing was sent. "
    "Keep content to a sentence or two on what matters to the user and send again; each card "
    "shows its own details."
)


def _unknown(card_id: str) -> str:
    return (
        f'cards lists "{card_id}", which no tool result gave in this chat\'s last '
        f"{RESTORE_TURNS} turns, so nothing was sent: call the tool again and list the card id "
        "its result gives you."
    )


def _shown_already(card_id: str) -> str:
    return (
        f'The card "{card_id}" was already shown, so nothing was sent. Send again without it in '
        "cards; refer to it in content if you need to."
    )


def offered(context: ToolContext) -> bool:
    """Whether this call's run can show info cards: a run that talks to the user through
    SendToUser, as Grok Bot offers render cards only where its cards reach the user."""
    return SEND_TO_USER in context.offered


def headline(
    context: ToolContext, *, title: str, source: str, url: str, published_at: float | None
) -> str | None:
    """Register the headline card of a story the call read, and give its id; None where cards
    aren't offered or the story has no title or web page to open."""
    if not offered(context):
        return None
    try:
        card = Headline(
            kind="headline", title=title[:300], source=source, url=url, published_at=None
        )
    except ValidationError:
        return None
    shown: Card = {**card.model_dump(mode="json"), "published_at": published_at}
    return info_card_ids.register(
        context.database,
        session_id=context.session_id,
        call_id=context.tool_call_id,
        card=shown,
        now=context.clock().timestamp(),
    )


# What a result's item is as a headline: its title, its web page and when it was published (Unix
# seconds, or None), or None for an item that is no story (a comment, a removed post).
type Story = Callable[[dict[str, Any]], tuple[str, str, float | None] | None]


def offer_headlines(
    context: ToolContext,
    items: Sequence[object],
    source: Callable[[dict[str, Any]], str],
    story: Story,
) -> bool:
    """Give each item that is a story its headline card's id (`card`), in place; whether any
    got one. None get one where cards aren't offered (`offered`)."""
    gave = False
    for item in items if offered(context) else ():
        if not isinstance(item, dict):
            continue
        read = cast(dict[str, Any], item)
        found = story(read)
        if found is None:
            continue
        title, url, published = found
        card_id = headline(
            context, title=title, source=source(read), url=url, published_at=published
        )
        if card_id is not None:
            read["card"] = card_id
            gave = True
    return gave


def when(value: object) -> float | None:
    """A published time as Unix seconds: a number of seconds, or an ISO 8601 time with its
    offset; None for anything else."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return moment.timestamp() if moment.tzinfo else None
    return None


def chosen(context: ToolContext, ids: Sequence[str]) -> list[Registered] | str:
    """The cards a send lists, each given by a tool result this turn or one of the chat's last
    `RESTORE_TURNS` turns, and not yet shown; why not, in words for the model."""
    if not offered(context):
        return UNAVAILABLE
    cards: list[Registered] = []
    for card_id in ids:
        found = info_card_ids.find(context.database, context.session_id, card_id)
        if found is None or not _lasts(context, found.call_id):
            return _unknown(card_id)
        if found.shown_by is not None:
            return _shown_already(card_id)
        cards.append(found)
    return cards


def show(context: ToolContext, ids: Sequence[str]) -> None:
    """Record that this SendToUser call showed the cards `ids`, in order."""
    info_card_ids.show(context.database, context.session_id, ids, context.tool_call_id)


def _lasts(context: ToolContext, call_id: str) -> bool:
    """Whether a card the call `call_id` gave can still be shown: the chat still holds the call,
    at most `RESTORE_TURNS` of the user's turns ago."""
    turns = info_card_ids.turns_since(context.database, context.session_id, call_id)
    return turns is not None and turns <= RESTORE_TURNS


_URL = re.compile(r"https?://[^\s<>\[\]\"'`]+")
_LIST_LINE = re.compile(r"^\s*(?:[-*+]|\d{1,2}[.)])\s+")
# Grok Bot's limit: a lead naming this many of its cards' items restates them.
_MOST_NAMES = 3


def restates(lead: str, cards: Sequence[Card]) -> bool:
    """Whether `lead` restates what `cards` show: one of their fallback lines, a link to one of
    their pages, a list line naming one of their items, or three or more of their names (Grok
    Bot's `findRenderCardRestatement` and `findNamedItemsRepetition`)."""
    if any(fallback_line(card) in lead for card in cards):
        return True
    linked = {_page(url) for url in _URL.findall(lead)}
    if any(_page(str(card.get("url", ""))) in linked for card in cards):
        return True
    names = list(dict.fromkeys(name for card in cards if (name := _name(card))))
    lowered = lead.lower()
    listed = [line for line in lowered.split("\n") if _LIST_LINE.match(line)]
    if any(name in line for line in listed for name in names):
        return True
    return _named(lowered, names) >= _MOST_NAMES


def _name(card: Card) -> str:
    name = card.get("title") or card.get("name") or card.get("item") or ""
    return str(name).strip().lower()


def _named(text: str, names: Sequence[str]) -> int:
    """How many of `names` `text` names, a longer name's words not counting again for a shorter
    one inside it."""
    claimed: list[tuple[int, int]] = []
    count = 0
    for name in sorted(names, key=len, reverse=True):
        spans = [
            (at.start(), at.end())
            for at in re.finditer(re.escape(name), text)
            if not any(start <= at.start() and at.end() <= end for start, end in claimed)
        ]
        if spans:
            count += 1
            claimed.extend(spans)
    return count


def _page(url: str) -> str:
    """A link as the page it opens, without the punctuation that ends a sentence around it."""
    url = url.rstrip(".,;:!?")
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1]
    parts = urlsplit(url)
    return parts._replace(scheme=parts.scheme.lower(), netloc=parts.netloc.lower()).geturl()
