"""A session as the rep sees it, stored or live: their messages, and each reply with its tool steps
and the user's corrections in order. A reply of a run that talks through SendToUser shows only the
messages it sent (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md)."""

import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace
from functools import partial
from typing import Any

from pydantic import TypeAdapter

from atlas.api.card_lists import session_cards
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.events import SentFileView
from atlas.api.contracts.info_cards import InfoCard
from atlas.api.contracts.stored_sessions import (
    HistoryApproval,
    HistoryComeback,
    HistoryCorrection,
    HistoryInfoCards,
    HistoryMessage,
    HistoryPart,
    HistoryScreenRequest,
    HistorySentMessage,
    HistoryText,
    HistoryToolStep,
    MessageRole,
)
from atlas.api.task_views import take_over_words
from atlas.store import asked_calls, closing_word_jobs, info_card_ids
from atlas.store.comebacks import ComebackFor, in_chat
from atlas.store.question_steps import Question
from atlas.store.sessions import DisplayMessage, display_turn
from atlas.tool_names import current_name
from atlas.tools.info_cards import SHOW_INFO_CARDS, cards_shown
from atlas.tools.registry import (
    BROWSER_ASK_USER,
    SEND_TO_USER,
    JsonObject,
    SentFile,
    SentMessage,
    as_sent,
    concrete_call,
    parse_arguments,
    read_sent,
    with_cards,
)
from atlas.tools.step_words import shown_summary, step_words

_INFO_CARDS = TypeAdapter(list[InfoCard])


def tool_step(
    call_id: str,
    name: str,
    arguments: dict[str, Any],
    *,
    ok: bool | None = None,
    summary: str = "",
    at: float | None = None,
) -> HistoryToolStep:
    """A tool call as the rep sees it: running (`ok` None) until `finish_tool_step` gives it its
    result."""
    words = step_words(name, arguments)
    return HistoryToolStep(
        kind="tool",
        tool_call_id=call_id,
        name=name,
        arguments=arguments,
        doing=words.doing,
        did=words.did,
        ok=ok,
        summary=summary,
        at=at,
    )


def finish_tool_step(
    parts: Sequence[HistoryPart], call_id: str, *, ok: bool, summary: str, at: float | None = None
) -> None:
    """Give the reply's step for `call_id` its result: whether it worked, how it went, when, and
    the info cards it showed."""
    for part in parts:
        if isinstance(part, HistoryToolStep) and part.tool_call_id == call_id:
            part.ok, part.summary = ok, summary
            if at is not None:
                part.at = at
            if ok:
                part.info_cards = info_cards(part.name, part.arguments)


def info_cards(name: str, arguments: Mapping[str, Any]) -> list[InfoCard]:
    """The info cards a step that worked showed: a `ShowInfoCards` call's own cards, read from
    its arguments; none for any other step."""
    if current_name(name) != SHOW_INFO_CARDS:
        return []
    return _INFO_CARDS.validate_python(cards_shown(dict(arguments)))


def history_messages(
    stored: Sequence[DisplayMessage],
    cards: Mapping[str, list[ApprovalCard]] | None = None,
    shown_cards: Mapping[str, Sequence[JsonObject]] | None = None,
    closing_jobs: Mapping[int, Sequence[str]] | None = None,
    asked: Collection[str] | None = None,
    comebacks: Mapping[int, ComebackFor] | None = None,
) -> list[HistoryMessage]:
    """Group the stored messages the way the rep saw them live: each run's assistant and tool
    messages become one reply, its text and tool steps in the order they happened, and a
    message the rep sent while the run worked sits in the reply where the run took it in. The
    approval cards a step proposed (`cards`, by tool call id) follow that step, as they stand,
    and the info cards a message showed (`shown_cards`, by its SendToUser call id,
    `store.info_card_ids.shown_in`) follow that message, which shows what its send's result says
    it showed (`as_sent`: every coding job's card). Words a run ended on that were sent for
    it carry the coding jobs whose cards they showed (`closing_jobs`, by message id,
    `store.closing_word_jobs.in_session`). What Atlas said by itself, with no run (`posted`), is a
    reply of its own. A reply a hidden wake started is left out when it shows nothing, and is a
    `comeback` when that wake is one of `comebacks` (`history_comebacks`); it shows nothing with
    no words, no parts, and no card asked by one of its calls (`asked`, the session's calls that
    asked a card, `store.asked_calls.in_session`; any call counts when not given)."""
    cards = cards or {}
    shown_cards = shown_cards or {}
    closing_jobs = closing_jobs or {}
    shown: list[HistoryMessage] = []
    # The SendToUser calls of private messages, by call id, until their results say they worked.
    sends: dict[str, dict[str, Any]] = {}
    private_cards: dict[str, tuple[str, JsonObject]] = {}
    # The replies hidden wakes started, by the id of the wake.
    woken: set[int] = set()
    for message in stored:
        match message.role:
            case "user" if message.display_metadata.out_of_band:
                reply = _reply_for(shown, message)
                reply.parts.append(
                    HistoryCorrection(
                        kind="correction",
                        message_id=message.id,
                        text=message.content,
                        reaction=message.display_metadata.reaction,
                    )
                )
                # The words a correction cut short are kept marked interrupted, but the rep
                # didn't stop the reply there.
                reply.interrupted = False
            case "user" if message.display_metadata.hidden:
                # A click waking Atlas: no message of the rep's, the reply it starts its own.
                reply = _entry(message, "atlas", text="")
                came = (comebacks or {}).get(message.id)
                reply.comeback = None if came is None else history_comeback(came)
                shown.append(reply)
                woken.add(message.id)
            case "user":
                entry = _entry(message, "rep", text=message.content)
                entry.reaction = message.display_metadata.reaction
                shown.append(entry)
            case "assistant" if message.display_metadata.posted:
                reply = _entry(message, "atlas", text="")
                shown.append(reply)
                _add_turn(reply, message)
            case "assistant" if message.display_metadata.private:
                _add_private_turn(
                    _reply_for(shown, message),
                    message,
                    sends,
                    private_cards,
                    tuple(closing_jobs.get(message.id, ())),
                )
            case "assistant":
                _add_turn(_reply_for(shown, message), message)
            case "tool":
                if shown and shown[-1].role == "atlas":
                    result = message.display_metadata
                    call_id = message.tool_call_id or ""
                    send = sends.pop(call_id, None)
                    message_sent = read_sent(send) if send is not None and result.ok else None
                    if isinstance(message_sent, SentMessage):
                        result_said = parse_arguments(message.content) or {}
                        message_sent = as_sent(message_sent, result_said)
                        if message_sent.cards:
                            message_sent = with_cards(message_sent, shown_cards.get(call_id, []))
                        shown[-1].parts.append(sent_part(call_id, message_sent))
                        if part := message_cards(call_id, message_sent, message.created_at):
                            shown[-1].parts.append(part)
                        shown[-1].text = message_sent.content
                    elif isinstance(message_sent, Question):
                        shown[-1].call_ids.append(call_id)
                    private_card = private_cards.pop(call_id, None)
                    if private_card and result.ok:
                        _add_private_card(shown[-1], call_id, private_card, message.created_at)
                    finish_tool_step(
                        shown[-1].parts,
                        call_id,
                        ok=bool(result.ok),
                        # Shown again, so a step stored before today's words reads them too.
                        summary=shown_summary(result.summary),
                        at=message.created_at,
                    )
                    _add_cards(shown[-1].parts, call_id, cards.get(call_id, []))
    return [entry for entry in shown if entry.id not in woken or _shows_something(entry, asked)]


# The history's grouping as one page uses it: `history_messages` with that page's cards and the
# rest bound, the stored messages its one argument.
type Grouping = Callable[[Sequence[DisplayMessage]], list[HistoryMessage]]


def chat_grouping(
    database: sqlite3.Connection, session_id: str, *, now: float
) -> partial[list[HistoryMessage]]:
    """`history_messages` bound to the chat's cards as they stand `now`, the info cards and
    coding jobs its messages showed and the calls that asked a card: the grouping its history
    pages, and its run going, are read with."""
    return partial(
        history_messages,
        cards=session_cards(database, session_id, now=now),
        shown_cards=info_card_ids.shown_in(database, session_id),
        closing_jobs=closing_word_jobs.in_session(database, session_id),
        asked=asked_calls.in_session(database, session_id),
    )


def history_comebacks(
    database: sqlite3.Connection, session_id: str, grouped: Grouping, *, now: float
) -> dict[int, ComebackFor]:
    """The chat's Comebacks (`comebacks.in_chat`) with each item's next check moved to its newest
    Comeback the history shows (`grouped`, the page's own grouping): a later one may stay silent,
    or its words join a reply after the user's turn, so whichever page holds the one that shows
    says the check, and no other page does; none says it when none shows. An item with a check
    ahead has its Comebacks read one turn each, newest first, until one shows."""
    came = in_chat(database, session_id, now=now)
    ahead = {c.item_id: c.next_check_at for c in came.values() if c.next_check_at is not None}
    said_on: dict[str, int] = {}
    for wake in sorted(came, reverse=True):
        item = came[wake].item_id
        if item in ahead and item not in said_on and _shown(database, session_id, wake, grouped):
            said_on[item] = wake
    return {
        wake: replace(c, next_check_at=ahead[c.item_id] if said_on.get(c.item_id) == wake else None)
        for wake, c in came.items()
    }


def _shown(database: sqlite3.Connection, session_id: str, wake: int, grouped: Grouping) -> bool:
    """Whether the history shows the reply the hidden wake `wake` started: its turn read as a page
    of one turn and grouped as the page groups it."""
    return any(entry.id == wake for entry in grouped(display_turn(database, session_id, wake)))


def history_comeback(came: ComebackFor) -> HistoryComeback:
    """A Comeback's item and next check, as its reply in the history says them."""
    return HistoryComeback(item_id=came.item_id, item=came.item, next_check_at=came.next_check_at)


def _shows_something(reply: HistoryMessage, asked: Collection[str] | None) -> bool:
    """Whether a reply a hidden wake started shows the user anything: a wake for news may end
    in silence (a Comeback, a coding job's end), and a run let go before it began says nothing.
    Its calls show nothing but a card one of them asked for."""
    cards = any(call in asked for call in reply.call_ids) if asked is not None else reply.call_ids
    return bool(reply.text or reply.parts or cards or reply.interrupted)


def _add_private_card(
    reply: HistoryMessage, call_id: str, call: tuple[str, JsonObject], at: float
) -> None:
    name, arguments = call
    if name == BROWSER_ASK_USER:
        purpose, reason = take_over_words(arguments)
        reply.parts.append(
            HistoryScreenRequest(
                kind="screen_request", tool_call_id=call_id, purpose=purpose, reason=reason, at=at
            )
        )
    elif cards := info_cards(name, arguments):
        reply.parts.append(
            HistoryInfoCards(kind="info_cards", tool_call_id=call_id, cards=cards, at=at)
        )


def _add_cards(parts: list[HistoryPart], call_id: str, cards: Sequence[ApprovalCard]) -> None:
    """Put the cards right after the step that proposed them (and any cards already there)."""
    at = next(
        (
            i + 1
            for i, part in enumerate(parts)
            if isinstance(part, HistoryToolStep) and part.tool_call_id == call_id
        ),
        len(parts),
    )
    while at < len(parts) and isinstance(parts[at], HistoryApproval):
        at += 1
    parts[at:at] = [HistoryApproval(kind="approval", card=card) for card in cards]


def _reply_for(shown: list[HistoryMessage], message: DisplayMessage) -> HistoryMessage:
    """The reply `message` belongs to: the one shown last, or a new one it starts."""
    last = shown[-1] if shown else None
    if last and last.role == "atlas":
        return last
    reply = _entry(message, "atlas", text="")
    shown.append(reply)
    return reply


def _entry(message: DisplayMessage, role: MessageRole, *, text: str) -> HistoryMessage:
    """A new entry, dated and numbered by the stored message it starts with."""
    return HistoryMessage(
        id=message.id,
        role=role,
        text=text,
        created_at=message.created_at,
        parts=[],
        interrupted=False,
        compacted=message.compacted,
    )


def _add_turn(reply: HistoryMessage, message: DisplayMessage) -> None:
    """One model call of the reply: its words, then the calls it made, still without results."""
    if message.content:
        reply.parts.append(HistoryText(kind="text", text=message.content))
    # The reply's answer is what its last model call wrote, as message.complete says it.
    reply.text = message.content
    # A stopped run's last message says so.
    reply.interrupted = message.display_metadata.interrupted
    # The rep's thumbs are kept on the reply's first assistant message.
    if message.display_metadata.rating:
        reply.rating = message.display_metadata.rating
    for call in message.tool_calls:
        name, arguments = concrete_call(call.name, call.arguments)
        reply.parts.append(
            tool_step(call.call_id, name, parse_arguments(arguments) or {}, at=message.created_at)
        )


def _add_private_turn(
    reply: HistoryMessage,
    message: DisplayMessage,
    sends: dict[str, dict[str, Any]],
    private_cards: dict[str, tuple[str, JsonObject]],
    jobs: tuple[str, ...],
) -> None:
    """One model call of a run that talks through SendToUser: its SendToUser calls, which become
    messages once their results say they worked, its words only when the run ended on them
    unsent (`sent`), with the cards of the coding jobs `jobs`, and its other calls by id alone."""
    reply.interrupted = message.display_metadata.interrupted
    if message.display_metadata.rating:
        reply.rating = message.display_metadata.rating
    if message.display_metadata.sent and message.content.strip():
        words = SentMessage("text", message.content.strip(), coding_jobs=jobs)
        reply.parts.append(sent_part(None, words))
        reply.text = message.content.strip()
    for call in message.tool_calls:
        name, arguments = concrete_call(call.name, call.arguments)
        if name == SEND_TO_USER:
            sends[call.call_id] = parse_arguments(arguments) or {}
        else:
            reply.call_ids.append(call.call_id)
            if current_name(name) in {SHOW_INFO_CARDS, BROWSER_ASK_USER}:
                private_cards[call.call_id] = (current_name(name), parse_arguments(arguments) or {})


def sent_part(call_id: str | None, message: SentMessage) -> HistorySentMessage:
    """A message Atlas sent, as a reply shows it."""
    return HistorySentMessage(
        kind="message",
        tool_call_id=call_id,
        type=message.type,
        content=message.content,
        images=[file_view(image) for image in message.images],
        attachment=file_view(message.attachment) if message.attachment else None,
        voice_memo=message.voice_memo,
        cards_at=message.cards_at,
        coding_jobs=list(message.coding_jobs),
    )


def message_cards(
    call_id: str | None, message: SentMessage, at: float | None = None
) -> HistoryInfoCards | None:
    """The info cards a message showed, as the part after it in its reply; None for a message
    that showed none."""
    if call_id is None or not message.info_cards:
        return None
    cards = _INFO_CARDS.validate_python(list(message.info_cards))
    return HistoryInfoCards(kind="info_cards", tool_call_id=call_id, cards=cards, at=at)


def file_view(file: SentFile) -> SentFileView:
    return SentFileView(path=file.path, alt=file.alt)
