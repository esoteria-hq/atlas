"""The card tour: the scripted model replies, calendar and Linear issue texts that let one run of
`up --fixture productivity` show a card of every kind from a routine, from Atlas's own work and
from a chat (features/cards.md). Every card is made by the real engine's own path: a routine run,
a signed Linear event or a chat message calls the tool that makes it (`DraftExternalMessage`,
`EditCalendarEvent`, `CreateLinearComment`, `CreateLinearIssue`, `AskUserQuestion` off a chat, a
`SendToUser` widget in one, `AskToConnect`, `PublishResultCard`), and the engine checks and keeps
it as it would any model's call. A chat talks as Atlas does in one: through `SendToUser`, its
Status line written automatically by the side model, a reaction by `ReactToMessage`
(docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md). Only the model's words are
scripted: each reply is routed by words the run's own input holds (the routine's instruction, the
user's chat message, the Linear issue's text), so the user can drive the tour in any order.
Nothing reaches a real account: Google, Linear and the cloud computer are the tests' fakes.

`queue` is called by `productivity-engine.py`'s `cards` scenario; `ROUTINES` are the routines the
recipe saves with `routine.save` as its precondition, and `EVENTS` the issue texts its `own-*`
scenarios post as signed Linear events. `WORKING` holds the `working` chat mid-turn until the
fixture's `release-work` scenario lets it go.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from tests.api.open_item_cards import on_its_item
from tests.api.open_item_writes import block
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.google_calendar import Event
from tests.fakes.side_calls import is_side_call, is_status_line_call, status_line_reply

type Json = dict[str, Any]

# The rep's own routines, saved by the recipe (`rpc routine.save`), each run with Run now.
ROUTINES: dict[str, Json] = {
    "prospects": {
        "name": "Weekly prospects",
        "instruction": "Find one new prospect at Fabrikam each week and draft the intro email",
    },
    "market": {
        "name": "Market read",
        "instruction": "Write one line on the sustainability software market each Monday",
    },
    "pipeline": {
        "name": "Pipeline review",
        "instruction": "Review the open pipeline every Monday and say what moved",
    },
    "portal": {
        "name": "Partner portal check",
        "instruction": "Check the partner portal for new registrations every Monday",
    },
    "inbox": {
        "name": "Inbox follow-ups",
        "instruction": "List the threads in my inbox that still owe a reply every Monday",
    },
    "hires": {
        "name": "New sales hires",
        "instruction": "Find prospects who hired a sales lead, from their company pages",
    },
    "accounts": {
        "name": "Key account renewals",
        "instruction": "List the key accounts whose renewal falls this quarter",
    },
    "follow_ups": {
        "name": "Proposal follow-ups",
        "instruction": "Draft a follow-up to everyone with an open proposal each Thursday",
    },
}
# The three follow-ups a routine's run and a chat draft, one account's emails that wait on the
# same yes: one card group (docs/adr/2026-11-09-one-card-for-many-approvals.md).
FOLLOW_UPS = (
    ("priya@acme.com", "Priya"),
    ("sam@globex.com", "Sam"),
    ("nina@fabrikam.com", "Nina"),
)

# The Linear issue's text for each piece of Atlas's own work (`fixture own-ask`, `own-stuck`,
# `own-result` post it as a signed event).
EVENTS = {
    "own-ask": "Acme asked for an SSO plan before signing; the pilot's start date is still open.",
    "own-stuck": "Acme's security questionnaire sits in their vendor portal, behind a sign-in.",
    "own-result": "Globex renewed for another year; their team asked for nothing new.",
}

# The user's chat messages the tour answers, typed into Home's ask box.
CHATS = {
    "send": "Get the Acme pilot moving: email Priya, book the kickoff and note it on ENG-42",
    "meetings": "Sort out my meetings this week",
    "questions": "Draft the Acme renewal",
    "connect": "Update the Acme deal in Nutshell",
    "routine": "Set up a Friday recap of my pipeline",
    "working": "Check where the Acme renewal stands",
    "thanks": "Thanks, that's all for today",
    "follow_ups": "Follow up with Priya, Sam and Nina on the proposal",
    "busy": "When does the Globex contract renew?",
    "helper": "Have a helper find when Initech renews",
    "results": "How did the Acme pilot go?",
}
# The `helper` chat's Subagent assignment.
INITECH_JOB = "Find Initech's renewal date"
# Where the `working` chat's turn waits, its Status line showing, until `release-work`.
WORKING = Hold()
# Where the `helper` chat's Subagent holds its answer until `release-helper`, after Atlas's
# turn has ended: a Subagent that ends first is told in Atlas's next call, with no report turn.
HELPER = Hold()
# Where the `results` chat's turn waits, its long answer showing, until `release-results`.
RESULTS = Hold()
# The fixture's scenarios that let each go.
HOLDS = {"release-work": WORKING, "release-helper": HELPER, "release-results": RESULTS}
PILOT_RESULTS_LONG_ENOUGH_TO_WRAP = (
    "The Acme pilot went well: 41 of the 50 seats were active in the last two weeks, support "
    "tickets fell by a third against the month before, and Priya said the team wants to keep "
    "the weekly pipeline review it gave them. The one open point is single sign-on, which their "
    "security team asked for before they sign the renewal."
)
# The chat question's widget: one question, its likely pick primary, and the user's own words
# allowed (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md).
RENEWAL_QUESTION: Json = {
    "prompt": "Which contract version should the renewal follow?",
    "options": [
        {"label": "Current", "value": "Follow the current contract", "style": "primary"},
        {"label": "Previous", "value": "Follow the previous contract"},
    ],
    "allowCustom": True,
}

# The user's calendar (`EditCalendarEvent` reads the event it changes): one each to move, cancel,
# decline and accept.
ACME_SYNC = "acme-sync"
GLOBEX_REVIEW = "globex-review"
CONTOSO_QBR = "contoso-qbr"
FABRIKAM_INTRO = "fabrikam-intro"


def calendar(google: FakeGoogle, address: str, now: datetime) -> None:
    """Four meetings later this week: two the rep organized, one Elena did, one Nina invited
    the rep to and the rep hasn't answered."""
    day = (now + timedelta(days=2)).replace(hour=15, minute=0, second=0, microsecond=0)
    half = timedelta(minutes=30)
    google.calendar(address).add(
        Event(ACME_SYNC, "Acme pilot sync", day, day + half, [("priya@acme.com", "accepted")]),
        Event(
            GLOBEX_REVIEW,
            "Globex renewal review",
            day + timedelta(hours=2),
            day + timedelta(hours=2) + half,
            [("marcus@globex.com", "accepted")],
        ),
        Event(
            CONTOSO_QBR,
            "Contoso quarterly review",
            day + timedelta(days=1),
            day + timedelta(days=1) + half,
            [("elena@contoso.com", "accepted"), (address, "accepted")],
            organizer="Elena Ruiz <elena@contoso.com>",
        ),
        Event(
            FABRIKAM_INTRO,
            "Fabrikam intro",
            day + timedelta(days=1, hours=2),
            day + timedelta(days=1, hours=2) + half,
            [("nina@fabrikam.com", "accepted"), (address, "needsAction")],
            organizer="Nina Patel <nina@fabrikam.com>",
        ),
    )


# Two chats asking for the same email (productivity-engine.py `same-email`).
SAME_EMAIL = (
    "Email Priya that the Acme renewal is ready",
    "Follow up with Priya on the Acme renewal",
)


def _holding(words: str) -> Callable[[Json], bool]:
    """A run's model call (never a side call) whose input holds `words`, read as the JSON it is
    sent as (an issue's text sits inside the run's context as written, apostrophes and all)."""
    return lambda body: (
        not is_side_call(body) and words in json.dumps(body.get("input"), ensure_ascii=False)
    )


# For the fixture's own scenarios, which route replies the same way.
holding = _holding


def queue(model: FakeOpenAI, *, address: str, issue: str, team: str) -> None:
    """Script every model reply of the tour, each routed to the run it belongs to."""
    _routines(model, address)
    _own_work(model, team)
    _chats(model, address, issue)
    _follow_ups_chat(model, address)
    _routine_chat(model)
    _talking(model)


def say(content: str, *, end_turn: bool = False) -> ToolCall:
    """A message Atlas sends the user in a chat, the only words a chat shows."""
    return ToolCall("SendToUser", {"content": content, **({"end_turn": True} if end_turn else {})})


type _Run = Callable[..., None]


def _routines(model: FakeOpenAI, address: str) -> None:
    def run(key: str, *replies: Any) -> None:
        for reply in replies:
            parts = reply if isinstance(reply, tuple) else (reply,)
            model.reply(*parts, when=_holding(ROUTINES[key]["instruction"]))

    _routine_results(run, address)
    _stuck_routines(run)
    # A routine's result.
    run(
        "accounts",
        ToolCall(
            "PublishResultCard",
            {
                "title": "Two key accounts renew this quarter",
                "text": "Acme and Globex renew this quarter.",
                "category": "save",
                "reason": "A renewal kept is revenue kept.",
                "intent": "result",
            },
        ),
    )


def _follow_ups(address: str) -> tuple[ToolCall, ...]:
    """Atlas's three follow-up drafts from `address`, made in one step."""
    return tuple(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": address,
                "to": [to],
                "subject": "Following up on the proposal",
                "body": f"Hi {name},\n\nAny thoughts on the proposal?\n\nDana",
            },
        )
        for to, name in FOLLOW_UPS
    )


def _routine_results(run: _Run, address: str) -> None:
    # Three approval cards of one kind from one run: one card group on Needs you.
    run(
        "follow_ups",
        (
            *_follow_ups(address),
            ToolCall(
                "PublishResultCard",
                {
                    "title": "Three proposal follow-ups are ready",
                    "text": "Priya, Sam and Nina have open proposals. The follow-ups wait for "
                    "your Send.",
                    "category": "answer",
                    "reason": "Open proposals go quiet without a nudge.",
                    "intent": "prepared_action",
                },
            ),
        ),
        "The follow-ups are drafted.",
    )
    # An approval card from a routine, and its result with Atlas's estimate (no deal behind it).
    run(
        "prospects",
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": address,
                "to": ["nina@fabrikam.com"],
                "subject": "Fabrikam's reporting season",
                "body": "Hi Nina,\n\nWorth a short call about your reporting season?\n\nDana",
            },
        ),
        ToolCall(
            "PublishResultCard",
            {
                "title": "An intro to Nina Patel at Fabrikam is ready",
                "text": "Nina leads sales at Fabrikam, which has no deal with you yet. "
                "The intro waits for your Send.",
                "category": "grow",
                "reason": "A first meeting could open a Fabrikam deal.",
                "intent": "prepared_action",
                "estimate": {
                    "amount": 18000,
                    "currency": "USD",
                    "basis": "A first Fabrikam order",
                    "how": "About twenty seats at a typical seat price",
                    "source": "A team Fabrikam's size usually buys about twenty seats",
                },
            },
        ),
        # Once the rep decides the intro, the run hears how it went.
        "The intro to Nina is decided.",
    )
    # A result card: something to know, nothing waits.
    run(
        "market",
        ToolCall(
            "PublishResultCard",
            {
                "title": "Carbon reporting rules widen next year",
                "text": "Mid-size companies in the EU start reporting next year, which "
                "brings Fabrikam and Contoso into scope.",
                "category": "grow",
                "reason": "New rules bring new buyers.",
                "intent": "result",
                "estimate": {
                    "amount": 40000,
                    "currency": "USD",
                    "basis": "Fabrikam and Contoso newly in scope",
                    "how": "Two accounts at a typical first order each",
                    "source": "The EU reporting rules and your usual first order",
                },
            },
        ),
    )


def _stuck_routines(run: _Run) -> None:
    # Stuck, fixed by Try again: the second run finishes.
    run(
        "pipeline",
        ToolCall(
            "PublishResultCard",
            {
                "title": "The pipeline review is stuck",
                "text": "Read last week's notes on the six open deals.",
                "category": "answer",
                "reason": "Keeps the weekly review going.",
                "stuck_reason": "The deals list didn't load, so what moved can't be said yet.",
                "stuck_fix": "try_again",
            },
        ),
        ToolCall(
            "PublishResultCard",
            {
                "title": "Acme moved to Proposal this week",
                "text": "Nothing else in the pipeline changed.",
                "category": "answer",
                "reason": "Keeps the weekly review going.",
                "intent": "result",
            },
        ),
    )
    # Stuck, fixed by Take over and Hand back on the cloud computer.
    run(
        "portal",
        ToolCall(
            "PublishResultCard",
            {
                "title": "The partner portal needs your sign-in",
                "text": "Opened the partner portal and reached its sign-in.",
                "category": "answer",
                "reason": "Keeps partner registrations from going unseen.",
                "stuck_reason": "A code goes to your phone; signed in, Atlas reads them.",
                "stuck_fix": "take_over",
            },
        ),
        ToolCall(
            "PublishResultCard",
            {
                "title": "No new partner registrations",
                "text": "The portal shows no registrations since last week.",
                "category": "answer",
                "reason": "Keeps partner registrations from going unseen.",
                "intent": "result",
            },
        ),
    )
    _stuck_until_connected_or_applied(run)


def _stuck_until_connected_or_applied(run: _Run) -> None:
    # Stuck, fixed by Connect: run it before Google is connected.
    run(
        "inbox",
        ToolCall(
            "PublishResultCard",
            {
                "title": "Inbox follow-ups need your Gmail",
                "text": "This routine lists the threads in your inbox that still owe a reply.",
                "category": "save",
                "reason": "Replies owed are the deals most likely to slip.",
                "stuck_reason": "No mailbox is connected, so there are no threads to read.",
                "stuck_fix": "connect",
                "connector": "google",
            },
        ),
        ToolCall(
            "PublishResultCard",
            {
                "title": "No thread owes a reply",
                "text": "Every thread in your inbox has had its answer.",
                "category": "save",
                "reason": "Replies owed are the deals most likely to slip.",
                "intent": "result",
            },
        ),
    )
    # Stuck, fixed by Try again.
    run(
        "hires",
        ToolCall(
            "PublishResultCard",
            {
                "title": "New sales hires needs a better source",
                "text": "Checked the company pages of 12 prospects: no new sales hires this week.",
                "category": "grow",
                "reason": "New sales leaders buy tools in their first months.",
                "stuck_reason": "Company pages didn't load; trying again reads them.",
                "stuck_fix": "try_again",
            },
        ),
        ToolCall(
            "PublishResultCard",
            {
                "title": "Fabrikam hired a new sales lead",
                "text": "Fabrikam's company page names Nina Patel as its new head of sales.",
                "category": "grow",
                "reason": "New sales leaders buy tools in their first months.",
                "intent": "result",
            },
        ),
    )


def _kept_item(text: str) -> ToolCall:
    def write(body: Json) -> Json:
        return {
            "action": "write",
            "block": block(
                {
                    "text": text,
                    "done_when": "The user has what the issue asks for.",
                    "waiting_on": "user",
                    "next": "Bring the user what this needs.",
                }
            ),
            "evidence": "The Linear issue says so.",
        }

    return ToolCall("UpdateOpenItems", write)


def _own_work(model: FakeOpenAI, team: str) -> None:
    # Each run keeps its Open item before asking its question or publishing its result. Linear
    # changes go through the user's permission level and Auto Review, as any model's would.
    asking = _holding(EVENTS["own-ask"])

    def issue(request_id: str, title: str) -> ToolCall:
        return ToolCall(
            "CreateLinearIssue",
            {"request_id": request_id, "fields": {"title": title, "teamId": team}},
        )

    model.reply(ToolCall("UpdateOpenItems", {"action": "read"}), when=asking)
    model.reply(_kept_item("Prepare Acme's SSO plan before signing."), when=asking)
    model.reply(issue("tour-issue-1", "SSO plan for the Acme pilot"), when=asking)
    model.reply(
        ToolCall(
            "AskUserQuestion",
            on_its_item(
                {
                    "heading": "Acme pilot start date",
                    "questions": [
                        {
                            "question": "When should the Acme pilot start?",
                            "options": ["This month", "Next month", "Once SSO is ready"],
                            "suggested": "Once SSO is ready",
                            "suggested_why": "Acme asked for an SSO plan before signing",
                        }
                    ],
                }
            ),
        ),
        when=asking,
    )
    model.reply(issue("tour-issue-2", "SSO plan for the Acme pilot, before it starts"), when=asking)
    model.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "The Acme SSO plan is ready",
                    "text": "The plan follows your start date. The Linear issue is ready.",
                    "category": "grow",
                    "reason": "SSO is what Acme asked for before signing.",
                    "intent": "result",
                }
            ),
        ),
        when=asking,
    )
    model.reply("The SSO issue is decided.", when=asking)
    model.reply(
        ToolCall("UpdateOpenItems", {"action": "read"}),
        when=_holding(EVENTS["own-stuck"]),
    )
    model.reply(
        _kept_item("Get Acme's security questionnaire done."),
        when=_holding(EVENTS["own-stuck"]),
    )
    model.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "Acme's questionnaire is behind a sign-in",
                    "text": "Found Acme's security questionnaire in their vendor portal.",
                    "category": "grow",
                    "reason": "The questionnaire stands between Acme and signing.",
                    "stuck_reason": "It needs a sign-in Atlas lacks; signed in, Atlas fills it in.",
                    "stuck_fix": "try_again",
                }
            ),
        ),
        when=_holding(EVENTS["own-stuck"]),
    )
    model.reply(
        ToolCall("UpdateOpenItems", {"action": "read"}),
        when=_holding(EVENTS["own-result"]),
    )
    model.reply(_kept_item("See Globex's renewal through."), when=_holding(EVENTS["own-result"]))
    model.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "Globex renewed for another year",
                    "text": "Nothing new was asked; the renewal stands as it was.",
                    "category": "save",
                    "reason": "A renewal kept is revenue kept.",
                    "intent": "result",
                }
            ),
        ),
        when=_holding(EVENTS["own-result"]),
    )


def _follow_ups_chat(model: FakeOpenAI, address: str) -> None:
    # Three follow-ups in a chat: one card group there, sent with one press.
    following = _holding(CHATS["follow_ups"])
    model.reply(say("Drafting the three follow-ups."), *_follow_ups(address), when=following)
    model.reply(say("The three follow-ups wait for your Send.", end_turn=True), when=following)
    model.fallback_reply(say("Sent.", end_turn=True), when=following)


def _chats(model: FakeOpenAI, address: str, issue: str) -> None:
    moving = _holding(CHATS["send"])
    kickoff = datetime.now(UTC).replace(hour=16, minute=0, second=0, microsecond=0) + timedelta(
        days=3
    )
    model.reply(
        say("On it: the email to Priya, the kickoff and a note on ENG-42."),
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "account": address,
                "to": ["priya@acme.com"],
                "subject": "Acme pilot: next steps",
                "body": "Hi Priya,\n\nThe pilot plan is in our shared Acme folder. Kickoff invite"
                " to follow.\n\nDana",
            },
        ),
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "create",
                "account": address,
                "title": "Acme pilot kickoff",
                "start": kickoff.isoformat(),
                "end": (kickoff + timedelta(minutes=30)).isoformat(),
                "attendees": ["priya@acme.com"],
            },
        ),
        ToolCall(
            "CreateLinearComment",
            {
                "request_id": "tour-comment-1",
                "fields": {"issueId": issue, "body": "Kickoff booked with Priya."},
            },
        ),
        when=moving,
    )
    # The held comment's card is the whole ask: the turn ends with nothing said about the cards.
    model.reply("", when=moving)
    # Each decision wakes the chat to say how it went, in whatever order the user decides.
    model.reply(say("Sent, booked and commented.", end_turn=True), when=moving)
    model.fallback_reply(say("That one's done.", end_turn=True), when=moving)

    meetings = _holding(CHATS["meetings"])
    moved = kickoff.replace(hour=17) - timedelta(days=1)
    model.reply(
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "update",
                "account": address,
                "event_id": ACME_SYNC,
                "start": moved.isoformat(),
                "end": (moved + timedelta(minutes=30)).isoformat(),
            },
        ),
        ToolCall(
            "EditCalendarEvent", {"action": "cancel", "account": address, "event_id": GLOBEX_REVIEW}
        ),
        ToolCall(
            "EditCalendarEvent", {"action": "cancel", "account": address, "event_id": CONTOSO_QBR}
        ),
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "respond",
                "account": address,
                "event_id": FABRIKAM_INTRO,
                "response": "accepted",
            },
        ),
        when=meetings,
    )
    model.reply(say("Four changes wait for your yes.", end_turn=True), when=meetings)
    # Each of the four decisions wakes the chat on its own, so each gets this reply.
    model.fallback_reply(say("Done: your calendar has that change.", end_turn=True), when=meetings)

    questions = _holding(CHATS["questions"])
    # A widget is the last thing sent and ends the turn; the pick comes as the user's message.
    model.reply(
        say("I've started the renewal from Acme's terms."),
        ToolCall("SendToUser", {"type": "widget", "widget": RENEWAL_QUESTION}),
        when=questions,
    )
    model.reply(say("Thanks: the renewal follows that.", end_turn=True), when=questions)

    # Nutshell connects with a key, so the fixture's server, set up with no client IDs, offers it
    # (an app signed in to with OAuth, such as HubSpot, is refused there).
    connect = _holding(CHATS["connect"])
    model.reply(
        say("The Acme deal can be updated once Nutshell is connected."),
        ToolCall("AskToConnect", {"connector": "nutshell", "why": "to update the Acme deal"}),
        when=connect,
    )
    model.reply("The Acme deal can be updated once Nutshell is connected.", when=connect)
    model.reply(
        say("Without Nutshell, the Acme deal stays as it is there.", end_turn=True), when=connect
    )


def _routine_chat(model: FakeOpenAI) -> None:
    # A routine asked for in a chat saves at once, after the writing-routines skill, with no card:
    # Atlas says so in its own words, and the Routines page is where it is changed.
    routine = _holding(CHATS["routine"])
    model.reply(ToolCall("Skill", {"name": "writing-routines"}), when=routine)
    model.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Friday recap",
                "prompt": "Recap what moved in my pipeline this week. Tell me here.",
                "schedule": "0 17 * * 5",
            },
        ),
        when=routine,
    )
    model.reply(
        say("Saved: every Friday at 5 pm I recap your pipeline here.", end_turn=True), when=routine
    )


def _todo(item_id: str, content: str, status: str) -> ToolCall:
    return ToolCall(
        "TodoWrite",
        {"todos": [{"id": item_id, "content": content, "status": status}], "merge": False},
    )


def _status_for(model: FakeOpenAI, needle: str, phrase: str) -> None:
    model.fallback_reply(
        status_line_reply(phrase),
        when=lambda body: (
            is_status_line_call(body)
            and needle in json.dumps(body.get("input"), ensure_ascii=False)
        ),
    )


def _talking(model: FakeOpenAI) -> None:
    # A turn that works a while: the first message at once, the Status line beside the moving orb,
    # held at `WORKING` so the user can watch it and send words and a file into the turn, which
    # its next step reads; then the result, which clears the line.
    working = _holding(CHATS["working"])
    _status_for(model, "Acme renewal", "is reading the Acme renewal thread")
    _status_for(model, "Initech", "is checking when Initech renews")
    _status_for(model, "Acme pilot", "is reading the pilot results")
    model.reply(
        say("Checking the Acme renewal now."),
        _todo("acme", "Check Acme renewal", "in_progress"),
        when=working,
    )
    # Held after its call; a message sent meanwhile waits for this step and joins the next one.
    model.reply(_todo("acme", "Check Acme renewal", "completed"), WORKING, when=working)
    model.reply(
        say("Acme renews on 30 November; nothing in the thread is open.", end_turn=True),
        when=working,
    )
    # A turn the model API fails in: Atlas sends its answer without ending the turn, the next
    # model call fails (the API busy), and the turn carried on a few seconds later ends on the
    # same words, which the user already has.
    busy = _holding(CHATS["busy"])
    model.reply(say("Globex renews on 1 March."), when=busy)
    model.fail(503, when=busy)
    model.reply("Globex renews on 1 March.", when=busy)
    # A turn that hands the work to a Subagent: Atlas says a helper is on it and ends the turn;
    # the helper's report wakes it again with no new message from the user, and the answer it
    # ends on in words reaches the user. A helper that finished before Atlas heard it started has
    # its report in the Task's result: Atlas answers from it in the same turn, as a model would.
    helper = _holding(CHATS["helper"])
    model.reply(
        ToolCall(
            "Task", {"subagent_type": "executor", "description": "Subagent", "prompt": INITECH_JOB}
        ),
        when=lambda body: helper(body) and not _assigned(body),
    )
    model.reply(
        say("A helper is on it.", end_turn=True),
        when=lambda body: helper(body) and not _assigned(body) and not _heard(body),
    )
    model.reply(HELPER, "Renewal: 1 April.", when=_assigned)
    model.reply(
        "Initech renews on 1 April.", when=lambda body: helper(body) and not _assigned(body)
    )
    model.reply(
        say("Initech renews on 1 April.", end_turn=True),
        when=lambda body: helper(body) and not _assigned(body) and _told_nobody_saw(body),
    )
    _long_answer_held_then_ending_on_it(model)
    # A small thanks: a reaction on the user's message is the whole reply.
    model.reply(
        ToolCall(
            "ReactToMessage",
            lambda body: {
                "message_address": _address_of(body, CHATS["thanks"]),
                "emoji": "👍",
                "end_turn": True,
            },
        ),
        when=_holding(CHATS["thanks"]),
    )


def _long_answer_held_then_ending_on_it(model: FakeOpenAI) -> None:
    results = _holding(CHATS["results"])
    model.reply(
        say("Checking the results now."),
        _todo("pilot", "Read pilot results", "in_progress"),
        when=results,
    )
    model.reply(
        say(PILOT_RESULTS_LONG_ENOUGH_TO_WRAP),
        _todo("pilot", "Read pilot results", "completed"),
        when=results,
    )
    model.reply(RESULTS, PILOT_RESULTS_LONG_ENOUGH_TO_WRAP, when=results)


def _assigned(body: Json) -> bool:
    """The `helper` chat's Subagent's model call: its prompt holds its assignment
    (`harness.assignment`), which the parent's calls never do."""
    assignment = f"Your assignment: {INITECH_JOB}"
    return not is_side_call(body) and assignment in json.dumps(body, ensure_ascii=False)


def _told_nobody_saw(body: Json) -> bool:
    """A call after the undelivered-reply reminder (`undelivered_reply`)."""
    return "Nobody saw that text" in json.dumps(body.get("input"), ensure_ascii=False)


def _heard(body: Json) -> bool:
    """A `helper` chat's call that already carries its Subagent's report."""
    return "Renewal: 1 April." in json.dumps(body.get("input"), ensure_ascii=False)


_ADDRESS = re.compile(r"^\[(t\d+u)\] ")


def _address_of(body: Json, words: str) -> str:
    """The address the run put first on the user's message holding `words` (`store.reactions`)."""
    for item in reversed(body.get("input", [])):
        said = str(item.get("content", "")) if item.get("role") == "user" else ""
        if words in said and (found := _ADDRESS.match(said)):
            return found.group(1)
    raise ValueError(f"no message of the user's holds {words!r}")
