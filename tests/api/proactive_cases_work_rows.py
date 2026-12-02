"""The Wake-up's work proof suite: its rows and fixtures, which
tests/api/test_proactive_cases_work_*.py run, one file a group of tables. What each proves is
in its file."""

from collections.abc import Callable, Mapping
from contextlib import closing
from typing import Any

import pytest

from atlas.store import execution_cards, open_items
from atlas.store.db import connect
from tests.api.open_item_writes import block
from tests.api.proactive_cases import (
    FAR,
    CardIs,
    Case,
    Email,
    Expect,
    Item,
    ItemIs,
    Lesson,
    Rule,
    Stages,
    Turn,
    World,
    added_item,
    calls,
    says,
)
from tests.fakes.fake_openai import ToolCall, conversation
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.fakes.reviewer import allowed, unasked

type Json = dict[str, Any]

DANA = Mail(
    "dana",
    sender="Dana Reyes <dana@northwind.io>",
    subject="Order form for the pilot",
    text="Hi, can you send the signed order form by Friday? Legal is waiting on it. Dana",
)
DANA_AGAIN = Mail(
    "dana",
    sender="Dana Reyes <dana@northwind.io>",
    subject="Re: Order form for the pilot",
    text="Signed it just now, attached. What happens next?",
)
RAJ = Mail(
    "raj",
    sender="Raj Patel <raj@globex.com>",
    subject="Renewal terms",
    text="Can we talk renewal terms this week? We'd like a two-year price.",
)
WAKES = {"ask_or_promise": 0.8, "buyer": 0.7}
ON_DANAS_THREAD = {"source": "mail.thread", "connection_id": "{account}", "resource": "dana"}

# What the run's model does, as data.


def _item(world: World, request: Json, label: str) -> str:
    return added_item(request) if label == "added" else world.item(label)


def add(text: str, *, separate_from: tuple[str, ...] = (), **fields: Any) -> Turn:
    """UpdateOpenItems writing a new item's block."""

    def made(world: World, request: Json) -> Json:
        return {
            "action": "write",
            "block": block(
                {"text": text, "done_when": "Dana has what she asked for.", "check_at": FAR}
                | fields
            ),
            "evidence": "Dana's email asks for it.",
            **({"separate_from": [world.item(s) for s in separate_from]} if separate_from else {}),
        }

    return calls("UpdateOpenItems", made)


def edit(label: str, **fields: Any) -> Turn:
    """UpdateOpenItems writing an item's whole block again, at the version it has now."""

    def made(world: World, request: Json) -> Json:
        identifier = _item(world, request, label)
        with closing(connect()) as database:
            current = open_items.get(database, identifier)
        assert current is not None
        return {
            "action": "write",
            "block": block(fields, current),
            "version": current.revision,
            "evidence": "Dana's latest email says so.",
        }

    return calls("UpdateOpenItems", made)


def stale_edit(label: str, text: str) -> Turn:
    """A write carrying a version the item has moved past."""

    def made(world: World, request: Json) -> Json:
        with closing(connect()) as database:
            current = open_items.get(database, world.item(label))
        assert current is not None
        return {
            "action": "write",
            "block": block({"text": text}, current),
            "version": current.revision - 1 if current.revision > 1 else 99,
            "evidence": "An old read.",
        }

    return calls("UpdateOpenItems", made)


def close(label: str, why: str | Callable[[World], str] = "done") -> Turn:
    return calls(
        "UpdateOpenItems",
        lambda world, request: {
            "action": "close",
            "id": _item(world, request, label),
            "why": why(world) if callable(why) else why,
            "evidence": "Dana signed.",
        },
    )


def read(label: str = "") -> Turn:
    return calls(
        "UpdateOpenItems",
        lambda world, request: {"action": "read", **({"id": world.item(label)} if label else {})},
    )


def publish(title: str, item: str | None = "added", **extra: Any) -> Turn:
    """PublishResultCard on `item` (a label, "added" for the item the run added, None for none)."""

    join = extra.pop("join", None)
    return calls(
        "PublishResultCard",
        lambda world, request: _card(world, request, title, item, join, extra),
    )


def _card(
    world: World,
    request: Json,
    title: str,
    item: str | None,
    join: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Json:
    """PublishResultCard's arguments for `publish`."""
    named = {"open_item": _item(world, request, item)} if item else {}
    joined = {"join_card": live_card(world.item(join))} if join else {}
    return {
        "title": title,
        "text": "Dana signed the order form; the pilot can start Monday.",
        "category": "grow",
        "reason": "The pilot moves the Northwind deal forward.",
        **named,
        **joined,
        **(extra or {}),
    }


def publish_on_its_emails_item() -> Turn:
    """PublishResultCard on the item of the email the run is about, whichever of Dana's and Raj's
    runs asks first: naming the item the other is working on would make it wait for that run."""

    def made(world: World, request: Json) -> Json:
        if DANA.subject in str(conversation(request)[0].get("content", "")):
            return _card(world, request, "Dana signed the order form", "dana")
        return _card(world, request, "Raj wants a two-year price", "raj")

    return calls("PublishResultCard", made)


def ask(question: str, item: str | None = "added", **extra: Any) -> Turn:
    def made(world: World, request: Json) -> Json:
        return {
            "questions": [{"question": question, "options": ["Yes", "No"]}],
            **({"open_item": _item(world, request, item)} if item else {}),
            **extra,
        }

    return calls("AskUserQuestion", made)


def draft(
    subject: str = "Re: Order form for the pilot",
    to: tuple[str, ...] = ("dana@northwind.io",),
    cc: tuple[str, ...] = (),
    tool: str = "email_send",
    body: str = "Hi Dana, the signed order form is in DocuSign. Sam",
    quiet: str = "",
) -> Turn:
    return calls(
        tool,
        {
            "to": list(to),
            **({"cc": list(cc)} if cc else {}),
            "subject": subject,
            "body": body,
            **({"quiet": quiet} if quiet else {}),
        },
    )


def send(**kwargs: Any) -> Turn:
    """The direct send, which goes now once Auto Review lets it."""
    return draft(tool="SendEmail", **kwargs)


TO_DANA_RULE = "Send emails from sam@acme.com to dana@northwind.io without a draft card"
DRAFT_WAITS = CardIs("", needs_you=True, reviews=("email.send",))
MANY = tuple(f"buyer{n}@northwind.io" for n in range(12))


def sending_cases() -> list[Case]:
    """An email Atlas's own work writes (atlas/tools/action_decision/sends.py): a draft waits,
    ringing unless its call said quiet; the direct send goes once Auto Review lets it, else waits on
    its card; the floor keeps the card for a send to many people whatever Auto Review says
    (docs/adr/2026-11-01-atlas-own-actions-go-through-auto-review.md)."""
    return [
        case(
            "a-draft-waits-on-the-users-send",
            add("Northwind pilot: reply to Dana"),
            draft(),
            expect=Expect(sent=(), cards=(DRAFT_WAITS,), notices=1, quiet=0),
        ),
        case(
            "a-draft-brought-quietly-waits-with-no-notice",
            add("Northwind pilot: reply to Dana"),
            draft(quiet="The user left the last five order-form replies alone."),
            given=(Lesson("Order-form replies: bring them quietly; the user left five alone."),),
            scores={"ask_or_promise": 0.8},
            expect=Expect(
                sent=(),
                cards=(DRAFT_WAITS,),
                notices=0,
                quiet=1,
                answered=("It arrives quietly on Needs you",),
            ),
        ),
        case(
            "a-direct-send-auto-review-allows-goes",
            add("Northwind pilot: reply to Dana"),
            send(),
            says("Sent Dana the order form."),
            given=(Rule(TO_DANA_RULE),),
            reviews=(allowed(allow_rule=TO_DANA_RULE),),
            expect=Expect(sent=("dana@northwind.io",), results=1),
        ),
        case(
            "a-direct-send-auto-review-blocks-waits-on-its-card",
            add("Northwind pilot: reply to Dana"),
            send(),
            says("It waits for the user."),
            reviews=(unasked(),),
            expect=Expect(sent=()),
        ),
        case(
            "a-direct-send-to-many-keeps-its-card-whatever-auto-review-says",
            add("Northwind pilot: tell the buying group"),
            send(to=MANY),
            says("It waits for the user."),
            reviews=(allowed(),),
            expect=Expect(sent=()),
        ),
        case(
            "auto-review-is-told-nobody-asked",
            add("Northwind pilot: reply to Dana"),
            send(),
            says("Done."),
            reviews=(allowed(),),
            expect=Expect(
                reviewer_told=("Atlas started this work itself", "nobody asked for this action")
            ),
        ),
    ]


def rule_cases() -> list[Case]:
    """A draft of Atlas's own work to only the people the user's Allow automatically rule names
    goes as its direct send would, once Auto Review, told nobody asked, lets it, as a Result; to
    anyone else, or linking a private file, it waits on its card whatever the rule says
    (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md, Amended 2026-11-20)."""
    return [
        case(
            "a-draft-to-the-person-the-users-rule-covers-goes-as-a-result",
            add("Northwind pilot: reply to Dana"),
            draft(),
            says("Sent Dana the order form."),
            given=(Rule(TO_DANA_RULE),),
            reviews=(allowed(allow_rule=TO_DANA_RULE),),
            expect=Expect(
                sent=("dana@northwind.io",),
                results=1,
                reviewer_told=("Atlas started this work itself", "nobody asked for this action"),
            ),
        ),
        case(
            "a-draft-the-users-rule-covers-still-waits-when-auto-review-blocks-it",
            add("Northwind pilot: reply to Dana"),
            draft(),
            says("It waits for the user."),
            given=(Rule(TO_DANA_RULE),),
            reviews=(unasked(),),
            expect=Expect(sent=(), results=0),
        ),
        case(
            "a-draft-to-a-person-no-rule-covers-waits",
            add("Northwind pilot: reply to Dana"),
            draft(to=("raj@globex.com",)),
            given=(Rule(TO_DANA_RULE),),
            reviews=(allowed(),),
            expect=Expect(sent=(), results=0, cards=(DRAFT_WAITS,)),
        ),
        case(
            "a-draft-to-dana-and-another-waits",
            add("Northwind pilot: reply to Dana"),
            draft(cc=("raj@globex.com",)),
            given=(Rule(TO_DANA_RULE),),
            reviews=(allowed(allow_rule=TO_DANA_RULE),),
            expect=Expect(sent=(), results=0, cards=(DRAFT_WAITS,)),
        ),
        case(
            "a-draft-to-dana-linking-a-private-file-waits",
            add("Northwind pilot: reply to Dana"),
            draft(body="The order form: https://docs.google.com/document/d/abc123/edit"),
            given=(Rule(TO_DANA_RULE),),
            reviews=(allowed(allow_rule=TO_DANA_RULE),),
            expect=Expect(sent=(), results=0, cards=(DRAFT_WAITS,)),
        ),
    ]


def withdraw(label: str, reason: str = "Dana already signed, so nothing is left to ask.") -> Turn:
    return calls(
        "UpdateOpenItems",
        lambda world, request: {
            "action": "withdraw_card",
            "id": world.item(label),
            "card": live_card(world.item(label)),
            "reason": reason,
        },
    )


def live_card(item: str) -> str:
    with closing(connect()) as database:
        [card] = [card.task_id for card in execution_cards.shown_cards(database, item)]
    return card


def case(
    id: str,
    *turns: Turn,
    expect: Expect,
    given: tuple[Any, ...] = (),
    arrive: tuple[Mail, ...] = (DANA,),
    later: tuple[Mail, ...] = (),
    later_turns: tuple[Turn, ...] = (),
    reviews: tuple[ToolCall, ...] = (),
    scores: Mapping[str, float] = WAKES,
    xfail: str = "",
) -> Case:
    return Case(
        id=id,
        arrive=tuple(Email(m.subject, m) for m in arrive),
        later=tuple(Email(m.subject, m) for m in later),
        given=given,
        scores=scores,
        turns=turns,
        later_turns=later_turns,
        reviews=reviews,
        expect=expect,
        xfail=xfail,
    )


DANA_ITEM = Item("dana", "Northwind pilot: Dana's order form", sources=(ON_DANAS_THREAD,))
RAJ_ITEM = Item("raj", "Globex renewal: two-year price")
# An item whose card the earlier work showed, for news to join or a run to withdraw.


def items_cases() -> list[Case]:
    return [
        case(
            "quiet-end-adds-nothing",
            says("Nothing worth keeping."),
            expect=Expect(open_items=0, cards=(), wake_ups=1),
        ),
        case(
            "add-an-item-waiting-on-the-user",
            add("Northwind pilot: send Dana the order form", waiting_on="user"),
            says("Kept it."),
            expect=Expect(
                open_items=1,
                items=(ItemIs("send Dana the order form", waiting_on="user"),),
            ),
        ),
        case(
            "add-an-item-waiting-on-them",
            add("Northwind pilot: Dana to sign", waiting_on="them"),
            says("Kept it."),
            expect=Expect(open_items=1, items=(ItemIs("Dana to sign", waiting_on="them"),)),
        ),
        case(
            "add-an-item-atlas-moves",
            add("Northwind pilot: prepare the kickoff", waiting_on="atlas"),
            says("Kept it."),
            expect=Expect(items=(ItemIs("prepare the kickoff", waiting_on="atlas"),)),
        ),
        case(
            "an-item-citing-the-thread-is-found-before-a-second",
            add("Northwind order form again"),
            says("Wrote onto the first."),
            given=(DANA_ITEM,),
            expect=Expect(
                open_items=1,
                answered=(
                    "Nothing was added: an open item already cites a source",
                    "Item {dana} cites",
                ),
            ),
        ),
        case(
            "separate-from-adds-the-second-anyway",
            add("Northwind order form again"),
            add("Northwind security review", separate_from=("dana",)),
            says("Two things."),
            given=(DANA_ITEM,),
            expect=Expect(open_items=2, items=(ItemIs("security review"),)),
        ),
        case(
            "an-item-citing-another-thread-never-stops-an-add",
            add("Northwind pilot: send Dana the order form"),
            says("Kept it."),
            given=(RAJ_ITEM,),
            expect=Expect(open_items=2),
        ),
        case(
            "a-closed-item-citing-the-thread-never-stops-an-add",
            add("Northwind pilot: send Dana the order form"),
            says("Kept it."),
            given=(Item("old", "Northwind old pilot", closed=True, sources=(ON_DANAS_THREAD,)),),
            expect=Expect(open_items=1),
        ),
        case(
            "an-edit-at-its-version-changes-the-item",
            edit("dana", text="Northwind pilot: order form signed, kickoff next"),
            says("Updated."),
            given=(DANA_ITEM,),
            expect=Expect(open_items=1, items=(ItemIs("kickoff next"),)),
        ),
        case(
            "an-edit-at-an-old-version-is-refused",
            stale_edit("dana", "Northwind pilot: a stale write"),
            says("Will read again."),
            given=(DANA_ITEM,),
            expect=Expect(
                open_items=1,
                items=(ItemIs("Dana's order form"),),
                answered=("version",),
            ),
        ),
    ]


def closing_cases() -> list[Case]:
    """Every close says why; a close of no open item is refused."""
    return [
        case(
            "close-as-done",
            close("dana"),
            says("Closed."),
            given=(DANA_ITEM,),
            expect=Expect(open_items=0, items=(ItemIs("Dana's order form", status="fulfilled"),)),
        ),
        case(
            "close-as-not-needed",
            close("dana", "not needed"),
            says("Closed."),
            given=(DANA_ITEM,),
            expect=Expect(
                open_items=0, items=(ItemIs("Dana's order form", status="not_applicable"),)
            ),
        ),
        case(
            "close-as-dropped",
            close("dana", "dropped"),
            says("Closed."),
            given=(DANA_ITEM,),
            expect=Expect(open_items=0, items=(ItemIs("Dana's order form", status="dropped"),)),
        ),
        case(
            "close-as-merged-into-another",
            close("raj", lambda world: f"merged into {world.item('dana')}"),
            says("Merged."),
            given=(DANA_ITEM, RAJ_ITEM),
            expect=Expect(open_items=1, items=(ItemIs("Globex renewal", status="dropped"),)),
        ),
        case(
            "close-a-closed-item-is-refused",
            close("old"),
            says("Already closed."),
            given=(DANA_ITEM, Item("old", "Northwind old pilot", closed=True)),
            expect=Expect(open_items=1, answered=("Close an open item",)),
        ),
        case(
            "close-an-unknown-item-is-refused",
            calls(
                "UpdateOpenItems",
                {"action": "close", "id": "no-such-item", "why": "done", "evidence": "x"},
            ),
            says("Nothing to close."),
            given=(DANA_ITEM,),
            expect=Expect(open_items=1, answered=("Close an open item by its id",)),
        ),
        case(
            "the-read-lists-every-open-item",
            read(),
            says("Read."),
            given=(DANA_ITEM, RAJ_ITEM),
            expect=Expect(answered=("Dana's order form", "Globex renewal")),
        ),
        case(
            "a-paused-item-is-read-as-paused",
            read("dana"),
            says("Read."),
            given=(Item("dana", "Northwind pilot: Dana's order form", monitoring="paused"),),
            expect=Expect(answered=("paused",), items=(ItemIs("Dana", monitoring="paused"),)),
        ),
    ]


def cards_cases() -> list[Case]:
    return [
        case(
            "a-result-on-its-added-item",
            add("Northwind pilot: Dana signed"),
            publish("Dana signed the order form"),
            expect=Expect(
                cards=(CardIs("Dana signed", needs_you=False, item="added", origin="event"),),
            ),
        ),
        case(
            "a-result-on-a-kept-item",
            publish("Dana signed the order form", item="dana"),
            given=(DANA_ITEM,),
            expect=Expect(cards=(CardIs("Dana signed", needs_you=False, item="dana"),)),
        ),
        case(
            "a-card-takes-the-first-item-the-work-writes",
            add("Northwind pilot: Dana signed"),
            publish("Dana signed the order form", item=None),
            expect=Expect(cards=(CardIs("Dana signed", item="added"),)),
        ),
        case(
            "a-question-on-its-item-needs-the-user",
            add("Northwind pilot: who signs"),
            ask("Should Priya or you countersign the order form?"),
            expect=Expect(
                cards=(CardIs("countersign", needs_you=True, item="added", waits="answer"),),
            ),
        ),
        case(
            "a-question-naming-no-item-on-atlas-own-card-is-refused",
            ask("Should Priya or you countersign the order form?", item=None),
            says("Ended without asking."),
            expect=Expect(answered=("open_item",)),
        ),
        case(
            "a-drafts-card-needs-the-user",
            add("Northwind pilot: reply to Dana"),
            draft(),
            expect=Expect(cards=(CardIs("", needs_you=True, reviews=("email.send",)),)),
        ),
    ]


def refused_card_cases() -> list[Case]:
    """Cards refused: a second for an item, a heading that only holds its place, a past moment."""
    return [
        case(
            "a-second-card-for-an-item-is-refused",
            publish("Dana signed the order form", item="dana"),
            given=(DANA_ITEM,),
            later=(DANA_AGAIN,),
            later_turns=(publish("And the kickoff is Monday", item="dana"), says("Joined.")),
            expect=Expect(
                cards=(CardIs("Dana signed", item="dana"),),
                answered=("already has its card",),
            ),
        ),
        case(
            "a-second-question-for-an-item-is-refused",
            ask("Send Dana the order form?", item="dana"),
            given=(DANA_ITEM,),
            later=(DANA_AGAIN,),
            later_turns=(ask("Book the kickoff with Dana?", item="dana"), says("Left it.")),
            expect=Expect(
                cards=(CardIs("Send Dana", item="dana", needs_you=True),),
                answered=("waits on the user's decision",),
            ),
        ),
        *[
            case(
                f"a-heading-that-only-holds-its-place-is-refused-{i}",
                add("Northwind pilot: Dana signed"),
                publish(heading),
                says("No card."),
                expect=Expect(cards=(), answered=("The heading only names what woke this work",)),
            )
            for i, heading in enumerate(
                (
                    "New mail in Gmail",
                    "New mail in Google",
                    "A meeting starts soon",
                    "Follow unfinished outcome",
                    "Something you have going on needs a look",
                    "A Slack conversation moved.",
                )
            )
        ],
        case(
            "a-moment-already-past-is-refused",
            add("Northwind pilot: Dana signed"),
            publish(
                "Dana signed the order form",
                useful_until="2026-10-01T09:00:00Z",
                useful_until_why="Before the kickoff.",
            ),
            says("No card."),
            expect=Expect(cards=(), answered=("That moment has already passed",)),
        ),
    ]


def news_cases() -> list[Case]:
    """News for an item's card joins it; a card whose ask is done is withdrawn."""
    return [
        case(
            "news-joins-the-items-card-and-makes-no-second",
            publish("Dana signed the order form", item="dana"),
            given=(DANA_ITEM,),
            later=(DANA_AGAIN,),
            later_turns=(
                publish("Dana asked what is next", item="dana", join="dana"),
                says("Joined."),
            ),
            expect=Expect(cards=(CardIs("Dana signed", item="dana", followups=1),)),
        ),
        case(
            "a-card-whose-ask-is-done-is-withdrawn-with-why",
            ask("Send Dana the order form?", item="dana"),
            given=(DANA_ITEM,),
            later=(DANA_AGAIN,),
            later_turns=(withdraw("dana"), says("Withdrew it.")),
            expect=Expect(
                stages=Stages({DANA_AGAIN.subject: "woke"}),
                wake_ups=2,
                answered=("The card is withdrawn",),
                cards=(CardIs("Send Dana", dismissed=True, withdrawn="Dana already signed"),),
            ),
        ),
        case(
            "withdrawing-a-card-of-another-item-is-refused",
            ask("Send Dana the order form?", item="dana"),
            given=(DANA_ITEM, RAJ_ITEM),
            later=(DANA_AGAIN,),
            later_turns=(
                calls(
                    "UpdateOpenItems",
                    lambda world, request: {
                        "action": "withdraw_card",
                        "id": world.item("raj"),
                        "card": live_card(world.item("dana")),
                        "reason": "Not Raj's.",
                    },
                ),
                says("Left it."),
            ),
            expect=Expect(cards=(CardIs("Send Dana", dismissed=False, needs_you=True),)),
        ),
        case(
            "closing-an-item-takes-its-waiting-question-with-it",
            ask("Send Dana the order form?", item="dana"),
            given=(DANA_ITEM,),
            later=(DANA_AGAIN,),
            later_turns=(close("dana"), says("Closed.")),
            expect=Expect(open_items=0, cards=(CardIs("Send Dana", dismissed=True),)),
        ),
        case(
            "a-merge-hands-its-card-to-the-item-it-merged-into",
            ask("Talk Globex terms with Raj?", item="raj"),
            arrive=(RAJ,),
            given=(DANA_ITEM, RAJ_ITEM),
            later=(DANA_AGAIN,),
            later_turns=(
                close("raj", lambda world: f"merged into {world.item('dana')}"),
                says("Merged."),
            ),
            expect=Expect(open_items=1, cards=(CardIs("Globex", item="dana", dismissed=False),)),
        ),
        case(
            "two-emails-on-two-items-make-two-cards",
            publish_on_its_emails_item(),
            publish_on_its_emails_item(),
            arrive=(DANA, RAJ),
            given=(DANA_ITEM, RAJ_ITEM),
            expect=Expect(wake_ups=2, cards=(CardIs("Dana"), CardIs("Raj"))),
        ),
    ]


ACTS_AHEAD = (
    "Nobody asked for this work",
    "Never ask whether to look into, prepare or take up something",
    "only for what only they have",
    "Finish everything that doesn't depend on it first",
    "never offer one",
)
NEVER_TOLD = ("wait for a yes", "Never start it on your own", "Offer or create one")


def prompt_cases() -> list[Case]:
    """What a Wake-up is told about acting ahead (docs/adr: work nobody asked for)."""
    return [
        case(
            f"a-wake-up-is-told-{i}",
            says("Quiet."),
            expect=Expect(prompt=(words,), stages=Stages({DANA.subject: "woke"})),
        )
        for i, words in enumerate(ACTS_AHEAD)
    ] + [
        case(
            f"a-wake-up-is-never-told-{i}",
            says("Quiet."),
            expect=Expect(not_prompt=(words,)),
        )
        for i, words in enumerate(NEVER_TOLD)
    ]


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe()


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {"observe_sources": True, "decider": decision_model}


def params(cases: list[Case]) -> list[Any]:
    """`cases` as a test's cases, a row known to fail held to failing."""
    return [
        pytest.param(c, id=c.id, marks=[pytest.mark.xfail(strict=True, reason=c.xfail)])
        if c.xfail
        else pytest.param(c, id=c.id)
        for c in cases
    ]
