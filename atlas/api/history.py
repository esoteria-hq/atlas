"""A session as the user sees it, stored or live: their messages, and each reply with its tool steps
and the user's corrections in order.

See docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md."""

import sqlite3
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from functools import partial
from typing import Any

from pydantic import TypeAdapter, ValidationError

from atlas.api.card_lists import session_cards
from atlas.api.contracts.approvals import ApprovalCard
from atlas.api.contracts.events import CodeStepDetail, SentFileView
from atlas.api.contracts.info_cards import InfoCard
from atlas.api.contracts.stored_sessions import (
    HistoryAiChange,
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
from atlas.api.contracts.teammates import MessageHandoffView
from atlas.api.task_views import take_over_details
from atlas.harness.code_step_detail import extract_code_detail
from atlas.store import ai_changes as ai_changes_store
from atlas.store import asked_calls, closing_word_jobs, info_card_ids
from atlas.store.ai_changes import AiChange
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
_CODE_DETAIL: TypeAdapter[CodeStepDetail] = TypeAdapter(CodeStepDetail)


def tool_step(
    call_id: str,
    name: str,
    arguments: dict[str, Any],
    *,
    ok: bool | None = None,
    summary: str = "",
    at: float | None = None,
) -> HistoryToolStep:
    """A tool call as the user sees it: running (`ok` None) until `finish_tool_step` gives it its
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


@dataclass(frozen=True)
class StepOutcome:
    """How a step ended, as its part shows it: whether it worked, how it went, when, an Atlas
    Code step's structured outcome, and any tool-owned info cards surfaced directly."""

    ok: bool
    summary: str
    at: float | None = None
    detail: CodeStepDetail | None = None
    result_cards: Sequence[Mapping[str, Any]] = ()
    output: str = ""


def finish_tool_step(parts: Sequence[HistoryPart], call_id: str, outcome: StepOutcome) -> None:
    """Give the reply's step for `call_id` its `outcome`, and the info cards it showed."""
    for part in parts:
        if isinstance(part, HistoryToolStep) and part.tool_call_id == call_id:
            part.ok, part.summary = outcome.ok, outcome.summary
            if outcome.at is not None:
                part.at = outcome.at
            if outcome.ok:
                part.info_cards = info_cards(
                    part.name,
                    part.arguments,
                    result_cards=outcome.result_cards,
                    output=outcome.output,
                )
            if outcome.detail is not None:
                part.detail = outcome.detail


def code_detail(detail: Mapping[str, Any] | None) -> CodeStepDetail | None:
    """An Atlas Code step's structured outcome (`ToolComplete.detail`) as the wire carries it;
    None for any other step, or one that fits none of CodeStepDetail's variants."""
    if detail is None:
        return None
    try:
        return _CODE_DETAIL.validate_python(detail)
    except ValidationError:
        return None


def _stored_detail(
    parts: Sequence[HistoryPart], call_id: str, output: str
) -> CodeStepDetail | None:
    for part in parts:
        if isinstance(part, HistoryToolStep) and part.tool_call_id == call_id:
            return code_detail(extract_code_detail(part.name, output))
    return None


def info_cards(
    name: str,
    arguments: Mapping[str, Any],
    result_cards: Sequence[Mapping[str, Any]] = (),
    *,
    output: str = "",
) -> list[InfoCard]:
    """The info cards a step that worked showed: a `ShowInfoCards` call's own cards, or a
    Direct Chat `GetWeather` result card; none for any other step."""
    canonical = current_name(name)
    if canonical == SHOW_INFO_CARDS:
        return _INFO_CARDS.validate_python(cards_shown(dict(arguments)))
    if result_cards:
        try:
            return _INFO_CARDS.validate_python([dict(card) for card in result_cards])
        except ValidationError:
            return []
    if canonical == "GetWeather" and output:
        parsed = parse_arguments(output)
        if parsed and parsed.get("card_id") is None and isinstance(parsed.get("card"), dict):
            try:
                return _INFO_CARDS.validate_python([parsed["card"]])
            except ValidationError:
                return []
    return []


def history_messages(
    stored: Sequence[DisplayMessage],
    cards: Mapping[str, list[ApprovalCard]] | None = None,
    shown_cards: Mapping[str, Sequence[JsonObject]] | None = None,
    closing_jobs: Mapping[int, Sequence[str]] | None = None,
    asked: Collection[str] | None = None,
    comebacks: Mapping[int, ComebackFor] | None = None,
    ai_changes: Mapping[int, AiChange] | None = None,
) -> list[HistoryMessage]:
    """Group the stored messages the way the user saw them live: each run's assistant and tool
    messages become one reply, its text and tool steps in order, and a message the user sent
    while the run worked sits where the run took it in. The approval cards a step proposed
    (`cards`) follow that step, and the info cards a message showed (`shown_cards`) follow that
    message. A reply a hidden wake started is left out when it shows nothing, and is a `comeback`
    when that wake is one of `comebacks`. Each of `ai_changes` sits in the reply that went on
    after its message."""
    cards = cards or {}
    shown_cards = shown_cards or {}
    closing_jobs = closing_jobs or {}
    shown: list[HistoryMessage] = []
    sends: dict[str, dict[str, Any]] = {}
    private_cards: dict[str, tuple[str, JsonObject]] = {}
    woken: set[int] = set()
    change: AiChange | None = None
    for message in stored:
        change = _note_change(shown, message, change)
        change = (ai_changes or {}).get(message.id, change)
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
                reply.interrupted = False
            case "user" if message.display_metadata.hidden:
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
                target = _tool_reply_for(shown)
                if target is not None:
                    result = message.display_metadata
                    call_id = message.tool_call_id or ""
                    send = sends.pop(call_id, None)
                    message_sent = read_sent(send) if send is not None and result.ok else None
                    if isinstance(message_sent, SentMessage) and message_sent.channel is None:
                        result_said = parse_arguments(message.content) or {}
                        message_sent = as_sent(message_sent, result_said)
                        if message_sent.cards:
                            message_sent = with_cards(message_sent, shown_cards.get(call_id, []))
                        target.parts.append(sent_part(call_id, message_sent))
                        if part := message_cards(call_id, message_sent, message.created_at):
                            target.parts.append(part)
                        target.text = message_sent.content
                    elif isinstance(message_sent, Question):
                        target.call_ids.append(call_id)
                    private_card = private_cards.pop(call_id, None)
                    if private_card and result.ok:
                        _add_private_card(target, call_id, private_card, message.created_at)
                    finish_tool_step(
                        target.parts,
                        call_id,
                        StepOutcome(
                            bool(result.ok),
                            shown_summary(result.summary),
                            message.created_at,
                            _stored_detail(target.parts, call_id, message.content),
                            output=message.content,
                        ),
                    )
                    _add_cards(target.parts, call_id, cards.get(call_id, []))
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
        ai_changes=ai_changes_store.in_chat(database, session_id),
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
    return any(entry.id == wake for entry in grouped(display_turn(database, session_id, wake)))


def history_comeback(came: ComebackFor) -> HistoryComeback:
    """A Comeback's item and next check, as its reply in the history says them."""
    return HistoryComeback(item_id=came.item_id, item=came.item, next_check_at=came.next_check_at)


def _shows_something(reply: HistoryMessage, asked: Collection[str] | None) -> bool:
    cards = any(call in asked for call in reply.call_ids) if asked is not None else reply.call_ids
    return bool(reply.text or reply.parts or cards or reply.interrupted)


def _note_change(
    shown: list[HistoryMessage], message: DisplayMessage, change: AiChange | None
) -> AiChange | None:
    """Put `change`, met just before, into the reply `message` belongs to. What still waits for its
    answer: a message the run took in on the way doesn't come between the two."""
    if message.role == "user" and message.display_metadata.out_of_band:
        return change
    if message.role == "assistant" and change is not None:
        reply = _reply_for(shown, message)
        reply.ai_changes.append(HistoryAiChange(at=len(reply.parts), **asdict(change)))
    return None


def _add_private_card(
    reply: HistoryMessage, call_id: str, call: tuple[str, JsonObject], at: float
) -> None:
    name, arguments = call
    if name == BROWSER_ASK_USER:
        details = take_over_details(arguments)
        reply.parts.append(
            HistoryScreenRequest(
                kind="screen_request",
                tool_call_id=call_id,
                purpose=details.purpose,
                reason=details.reason,
                at=at,
                offers=list(details.offers),
            )
        )
    elif cards := info_cards(name, arguments):
        reply.parts.append(
            HistoryInfoCards(kind="info_cards", tool_call_id=call_id, cards=cards, at=at)
        )


def _add_cards(parts: list[HistoryPart], call_id: str, cards: Sequence[ApprovalCard]) -> None:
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
    last = shown[-1] if shown else None
    if last and last.role == "atlas" and last.handoff is None:
        return last
    reply = _entry(message, "atlas", text="")
    shown.append(reply)
    return reply


def _tool_reply_for(shown: list[HistoryMessage]) -> HistoryMessage | None:
    for entry in reversed(shown):
        if entry.handoff is not None:
            continue
        if entry.role != "atlas":
            return None
        return entry
    return None


def _handoff(raw: str | None) -> MessageHandoffView | None:
    if not raw:
        return None
    try:
        return MessageHandoffView.model_validate_json(raw)
    except ValidationError:
        return None


def _entry(message: DisplayMessage, role: MessageRole, *, text: str) -> HistoryMessage:
    return HistoryMessage(
        id=message.id,
        role=role,
        text=text,
        created_at=message.created_at,
        parts=[],
        interrupted=False,
        compacted=message.compacted,
        handoff=_handoff(message.handoff_json),
    )


def _add_turn(reply: HistoryMessage, message: DisplayMessage) -> None:
    if message.display_metadata.thoughts:
        reply.thoughts.extend(message.display_metadata.thoughts)
    if message.display_metadata.thought_seconds is not None:
        reply.thought_seconds = round(
            (reply.thought_seconds or 0.0) + message.display_metadata.thought_seconds, 2
        )
    if message.content:
        reply.parts.append(HistoryText(kind="text", text=message.content))
    reply.text = message.content
    reply.interrupted = message.display_metadata.interrupted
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
