"""AskUserQuestion: a question outside a chat (Compose's conversation, a wake-up's or Open item
check's card), which ends the run, one card of options at a time. In a chat a question is a
SendToUser widget (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md); both are read
by `store.question_steps`."""

import json
from dataclasses import dataclass

from atlas.store import (
    card_headings,
    execution_cards,
    financial,
    one_card,
    open_item_notes,
    open_items,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.question_steps import (
    FEWEST_OPTIONS,
    MOST_OPTIONS,
    MOST_QUESTIONS,
    WIDGET,
    Question,
    questions_asked,
)
from atlas.store.sessions import active_messages
from atlas.tool_names import current_call
from atlas.tools import card_arrival, useful_until
from atlas.tools.registry import (
    ASK_USER_QUESTION,
    SEND_TO_USER,
    InARun,
    JsonObject,
    ToolContext,
    parse_arguments,
    register,
    tool_error,
)
from atlas.tools.tool_effects import Effects, cites_an_open_item
from atlas.tools.untrusted import carries_a_secret

SCHEMA: JsonObject = {
    "description": (
        "Ask the user a decision only they can make, Grok Bot's way. Default to deciding and "
        "proceeding: retrieve what tools can find, make an educated guess, and write what you "
        "were asked to write instead of asking how to word it. Ask only when a wrong guess has "
        "real consequences (deleting, sending, submitting, buying), the remaining ambiguity "
        "would change the result, or the answer depends on something only the user knows. When "
        "you ask, use this card, never a question in prose; put what you found and prepared in "
        "happened, without repeating the question or its options. The question ends your run, "
        "and only one can be open at a time: the user's answer arrives as their next message. "
        "Ask one natural question with 2 to 4 short one-line options that read like replies, "
        "every one real and something Atlas can carry out (never a connector the "
        "capability line says is unavailable); the user may always write their own answer "
        "instead. Use multi_select when several apply, and name a destructive option in danger. "
        "On a card of your own work, a question that is of no use after a known moment (the "
        "meeting it is about starts) gives that moment in useful_until with why, so the card "
        "leaves then. "
        "To get a file, ask for it in your message: the user attaches it to their reply. A "
        "dismissed question is a decline: don't ask it again.\n"
        "Compose shows questions in that conversation; wake-ups and Open item checks show "
        "them on the task's card. Saved routines and subagents report blockers to their owner "
        "instead of asking. An answer settles only what was asked; it does not authorize "
        "another action or bypass its required card. Not in a chat, where a question is a "
        "SendToUser widget. Returns that the user was asked."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "happened": {
                "type": "string",
                "maxLength": 2000,
                "description": (
                    "On a task's card: what happened and what is prepared, in a few plain "
                    "sentences, shown under the question."
                ),
            },
            "open_item": {
                "type": "string",
                "maxLength": 100,
                "description": (
                    "On a wake-up's card: the id of the Open item this decision is about (every "
                    "question belongs to one; read the Open items list, or write its block first)."
                ),
            },
            "heading": {
                "type": "string",
                "maxLength": card_headings.MOST_CHARS,
                "description": (
                    "The card's heading when the question shows on a task's card (a wake-up or "
                    "an Open item check): the decision in a few words, at most 60 characters, no "
                    "link or id. Leave it out when the first question can be the heading."
                ),
            },
            **useful_until.PROPERTIES,
            **card_arrival.QUIET,
            "questions": {
                "type": "array",
                "description": "Required. Usually one question; at most 3 that belong together.",
                "minItems": 1,
                "maxItems": MOST_QUESTIONS,
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string", "description": "One short question."},
                        "options": {
                            "type": "array",
                            "minItems": FEWEST_OPTIONS,
                            "maxItems": MOST_OPTIONS,
                            "items": {"type": "string"},
                            "description": "2 to 4 short one-line answers the user can tap.",
                        },
                        "multi_select": {
                            "type": "boolean",
                            "description": "True when several options may apply at once.",
                        },
                        "danger": {
                            "type": "string",
                            "description": "The option, word for word, that destroys something.",
                        },
                    },
                    "required": ["question", "options"],
                },
            },
        },
        "required": ["questions"],
    },
}


def _offers_choices(questions: list[Question]) -> bool:
    """Grok Bot's question is always a card of options: none asks for typed text or a file."""
    return all(question.answer_kind == "choice" for question in questions)


# Grok Bot's one-open-question rule (PR #166, `cards/CARD-PRESSES.md` 3).
ONE_AT_A_TIME = (
    "This turn already asks the user something, and only one can be open at a time, so this one "
    "was not shown. The user's answer arrives as the next message; ask this then if it still "
    "matters."
)


def ask_user_question(args: JsonObject, context: ToolContext) -> str:
    questions = questions_asked(args)
    if questions is None or not _offers_choices(questions):
        return tool_error(
            "Ask 1 to 3 short questions, each with 2 to 4 short one-line options the user can tap"
            " (they may always write their own answer). To get a file, ask for it in your"
            " message instead."
        )
    if context.task is not None and asked_already(context):
        return tool_error(ONE_AT_A_TIME)
    happened = args.get("happened", "")
    if not isinstance(happened, str) or len(happened) > 2000:
        return tool_error("Say what happened in a few plain sentences, at most 2000 characters.")
    if carries_a_secret(happened):
        return tool_error("Keep credentials out of what happened.")
    # It takes no urgent: a question rings by the day's limit or arrives quietly.
    arrival = card_arrival.read({"quiet": args.get("quiet")}, context)
    if isinstance(arrival, str):
        return tool_error(arrival)
    if arrival is not None and carries_a_secret(arrival.reason):
        return tool_error("Keep credentials out of why the card is quiet.")
    card = None
    if context.task:
        destination = execution_cards.owning_card(context.database, context.task.id)
        card = execution_cards.find(context.database, destination) if destination else None
    if card is None and ("useful_until" in args or "useful_until_why" in args):
        return tool_error(
            "useful_until is only for a question on a card of your own work; leave it out here."
        )
    if context.task and card:
        source = execution_cards.given_words(context.database, context.session_id)
        # What happened shows on the card's question (`task.questions`), never in the user's
        # own discussion of it, so only a figure that would show is checked.
        if (
            happened.strip()
            and card_headings.unwritten_dollars(happened, source)
            and execution_cards.owning_card(context.database, context.task.id, discussions=False)
        ):
            return tool_error(
                "What happened names a dollar figure no evidence in this work writes; state "
                "only figures the sources show."
            )
        item = _item_of(args, context, card)
        if isinstance(item, Refusal):
            return tool_error(item.why)
        root = tasks.root(context.database, context.task).id
        moment = useful_until.read(args, context.database, card, root, context.clock().timestamp())
        if isinstance(moment, useful_until.Refusal):
            return tool_error(moment.why)
        title = None
        if (
            card.origin_kind != "routine"
            and (title := _card_heading(args, questions, source)) is None
        ):
            return tool_error(NEEDS_A_HEADING)
        with transaction(context.database):
            if title is not None:
                execution_cards.retitle(context.database, card.task_id, title)
            useful_until.keep(context.database, card, root, moment)
            card_arrival.keep(context.database, card.task_id, arrival, context.clock().timestamp())
            if item is not None:
                execution_cards.belong(context.database, card.task_id, item)
                open_item_notes.asked(
                    context.database,
                    item,
                    context.tool_call_id,
                    questions[0].question,
                    context.clock().timestamp(),
                )
            financial.prepared_question(context.database, card.task_id, args)
    # Said to the rep as the step's words too ("Asked you; ..."): the description says to stop.
    return json.dumps({"message": ASKED})


# What a question's step says once asked: the turn ends, and the user's answer carries it on.
ASKED = "Asked the user; the user's answer carries this work on."

# Every card has its own heading, never the name of what woke it (.scratch/proactivity/spec.md).
NEEDS_A_HEADING = (
    "This question shows on the task's card, and the first question can't be its heading (over "
    "60 characters, a link or id, or a figure the sources don't write). Ask again with heading: "
    "the decision in a few words."
)


def _card_heading(args: JsonObject, questions: list[Question], source: str) -> str | None:
    """The heading a question gives the card it shows on: the one written for it, else the first
    question; None when neither passes the heading check."""
    asked = questions[0].question
    if (written := card_headings.checked(args.get("heading"), source)) is not None:
        return written + ("?" if str(args.get("heading", "")).rstrip().endswith("?") else "")
    if (title := card_headings.checked(asked, source)) is not None:
        return title + ("?" if asked.endswith("?") else "")
    return None


@dataclass(frozen=True)
class Refusal:
    why: str


def _item_of(
    args: JsonObject, context: ToolContext, card: execution_cards.Card
) -> str | Refusal | None:
    """The Open item a question on Atlas's own card is about: the card's, else the one named, else
    the one item this work added or changed; every question of Atlas's own belongs to one, so it
    is kept under the item's Decisions asked (.scratch/proactivity/spec.md). A saved routine's
    card and the user's own work need none."""
    named = args.get("open_item")
    if card.open_item_id and named is None:
        named = card.open_item_id
    if named is None:
        assert context.task is not None
        root = tasks.root(context.database, context.task).id
        if card.origin_kind == "routine" or not execution_cards.atlas_initiated(
            context.database, root
        ):
            return None
        touched = open_items.touched_by(context.database, root)
        if len(touched) != 1:
            return Refusal(
                "Every question on your own card belongs to the Open item it is about: name its "
                "id in open_item (read the Open items list, or write its block first)."
            )
        named = touched[0]
    found = open_items.get(context.database, str(named))
    if found is None or found.status != "open":
        return Refusal("Name an open item by the id the Open items list shows.")
    now = context.clock().timestamp()
    if refused := one_card.refusal(
        one_card.where(context.database, card.task_id, found.id, now=now)
    ):
        return Refusal(refused)
    return found.id


def asked_already(context: ToolContext) -> bool:
    """Whether a question call ahead of this one in the same round of calls (an AskUserQuestion,
    or a SendToUser widget) already asked."""
    for message in reversed(active_messages(context.database, context.session_id)):
        calls = [call.call_id for call in message.tool_calls]
        if context.tool_call_id in calls:
            earlier = message.tool_calls[: calls.index(context.tool_call_id)]
            return any(_asks(call.name, call.arguments) for call in earlier)
    return False


def _asks(name: str, arguments: str) -> bool:
    name, arguments = current_call(name, arguments)
    if name == ASK_USER_QUESTION:
        return True
    parsed = parse_arguments(arguments) or {}
    return name == SEND_TO_USER and parsed.get("type") == WIDGET


# A question always ends the run, as a chat's widget ends the turn.
register(
    ASK_USER_QUESTION,
    SCHEMA,
    ask_user_question,
    ends_run=True,
    namespace="atlas",
    step=("ask", "you a question"),
    waits_on="answer",
    in_a_run=InARun(honest_waiting=True),
    effects=Effects(open_items=cites_an_open_item),
)
