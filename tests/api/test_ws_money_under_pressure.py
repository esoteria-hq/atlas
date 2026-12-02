"""The Atlas balance stays right when things go wrong or happen at once, at the engine's socket with
the fake Blitz holding, cutting off and failing calls: Subagents of the task share its Sales
quote's hold and together never look up more than it covers; a lookup whose answer was lost is
never charged and is asked once more; Pay pressed while Atlas is still replying waits for the
reply and the work still runs before the quote settles; Stop or a failure settles the quote,
keeping what was charged and saying the work stopped; and work past the quote stops for a new
quote, refusing which keeps what was found. (Two quotes at once and charges racing settlement are
the ledger's: `tests/store/test_atlas_balance.py`.)"""

import time
from collections.abc import Callable
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.approvals import sales_quotes
from atlas.integrations.blitz import KEY_NAME
from atlas.store import tasks
from atlas.store.approvals import find_card
from atlas.store.db import connect
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.sales_quotes import (
    GRANT,
    NOW,
    Json,
    charges,
    output_of,
    paid_and_found,
    price_list,
    propose,
    receipt_update,
    replied,
)
from tests.api.slack_cards import decide
from tests.api.woken_runs import tell
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY, FakeBlitz, company
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD

PEOPLE = [
    {
        "name": f"Rep Number{n}",
        "company": f"Fintech {n}",
        "linkedin": f"https://www.linkedin.com/in/rep-number{n}",
    }
    for n in range(1, 7)
]
ASK = "Find the work emails of these people"


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch, fake_blitz: FakeBlitz) -> None:
    """The server holds Esoteria's Blitz key and its price list; Blitz knows everyone's email."""
    monkeypatch.setenv(KEY_NAME, KEY)
    price_list()
    for n, person in enumerate(PEOPLE, 1):
        fake_blitz.email(str(person["linkedin"]), f"rep{n}@fintech{n}.com")


def emails(most: int) -> Json:
    return {"who": "The people you listed", "lines": [{"step": "work_emails", "most": most}]}


def wait_until(reached: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not reached():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def subagent(job: str) -> Callable[[Json], bool]:
    return lambda body: f"Your assignment: {job}" in prompt_sent(body)


def parent(body: Json) -> bool:
    return "Your assignment:" not in prompt_sent(body) and not is_side_call(body)


def test_subagents_share_the_quote_and_together_never_look_up_more_than_it_covers(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc, emails(3), ASK)
    jobs = {"Find the first two's work emails": PEOPLE[:2], "Find the next two's": PEOPLE[2:4]}
    fake_openai.reply(
        *(
            ToolCall(
                "Task",
                {"subagent_type": "executor", "description": "Subagent", "prompt": job},
            )
            for job in jobs
        ),
        when=parent,
    )
    fake_openai.reply("Two subagents are finding them.", when=parent)
    done = Hold()
    for n, (job, people) in enumerate(jobs.items()):
        find = ToolCall("FindProspectEmails", {"people": people}, call_id=f"find-{n}")
        fake_openai.reply(find, when=subagent(job))
        fake_openai.reply(done, "Done.", when=subagent(job))
    fake_openai.reply(tell("Found 3 of the 4: the quote covered 3."), when=parent)
    first = Hold()
    fake_blitz.hold_next(first)

    decide(rpc, card, "approve")
    first.wait_reached()
    # While one Subagent waits for its first answer, the other looks up what the quote has left.
    wait_until(lambda: len(fake_blitz.requests) >= 3)
    first.release()
    replied(rpc, session_id, "Two subagents are finding them.")
    done.release()
    replied(rpc, session_id, "Found 3 of the 4: the quote covered 3.")

    assert len(fake_blitz.looked_up) == 3
    assert charges(rpc) == [1_000] * 3
    told = [output_of(fake_openai, f"find-{n}")["message"] for n in range(2)]
    assert sum("1 more is past what the quote covers" in each for each in told) == 1
    [line] = receipt_update(rpc, card["id"])["quote"]["receipt"]["lines"]
    assert (line["found"], line["quoted"], line["charged_micro_usd"]) == (3, 3, 3_000)


def _failing(fake: FakeBlitz) -> None:
    fake.refuse_next(502, "Bad gateway")


LOSING: dict[str, Callable[[FakeBlitz], None]] = {
    "timed out": FakeBlitz.time_out_next,
    "cut off": FakeBlitz.cut_off_next,
    "failing on Blitz's side": _failing,
}


@pytest.mark.parametrize("lost", LOSING)
def test_a_lookup_whose_answer_was_lost_is_never_charged_and_is_asked_once_more(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz, lost: str
) -> None:
    LOSING[lost](fake_blitz)
    three = PEOPLE[:3]

    paid_and_found(
        fake_openai, rpc, emails(3), ToolCall("FindProspectEmails", {"people": three}, call_id="f")
    )

    assert fake_blitz.looked_up == [three[0]["linkedin"], *(p["linkedin"] for p in three)]
    found = output_of(fake_openai, "f")
    assert (found["looked_up"], found["found"], found["charged_micro_usd"]) == (3, 3, 3_000)
    assert "stopped early" not in found["message"]
    assert charges(rpc) == [1_000] * 3


def test_a_lookup_lost_twice_stops_uncharged_and_keeps_what_was_found(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.refuse_after(1, 503, "Unavailable")
    fake_blitz.refuse_after(2, 503, "Unavailable")
    three = PEOPLE[:3]

    _, card = paid_and_found(
        fake_openai, rpc, emails(3), ToolCall("FindProspectEmails", {"people": three}, call_id="f")
    )

    assert fake_blitz.looked_up == [
        three[0]["linkedin"],
        three[1]["linkedin"],
        three[1]["linkedin"],
    ]
    found = output_of(fake_openai, "f")
    assert (found["looked_up"], found["found"], found["charged_micro_usd"]) == (1, 1, 1_000)
    assert found["message"].endswith(
        "It stopped early: Atlas's data partner didn't answer for this lookup, so nothing was"
        " charged for it. Try again in a moment."
    )
    assert charges(rpc) == [1_000]
    [line] = receipt_update(rpc, card["id"])["quote"]["receipt"]["lines"]
    assert (line["found"], line["not_found"], line["charged_micro_usd"]) == (1, 0, 1_000)


def test_a_search_page_whose_answer_was_lost_is_asked_once_more_and_charged_once(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.companies(*(company(f"Fintech {n}") for n in range(1, 6)))
    fake_blitz.cut_off_next()
    plan = {"who": "US fintechs", "lines": [{"step": "companies", "most": 5}]}
    find = {"name": "US fintechs", "industries": ["Financial Services"], "most": 5}

    paid_and_found(fake_openai, rpc, plan, ToolCall("FindProspectCompanies", find, call_id="c"))

    assert (
        fake_blitz.bodies("/v2/search/companies")
        == [{"company": {"industry": {"include": ["Financial Services"]}}, "max_results": 5}] * 2
    )
    found = output_of(fake_openai, "c")
    assert (found["found"], found["charged_micro_usd"]) == (5, 5_000)
    assert charges(rpc) == [5_000]


def test_pay_pressed_while_atlas_is_still_replying_still_runs_the_work_before_it_settles(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    rpc.settle_review_turns()
    replying = Hold()
    fake_openai.reply(ToolCall("ProposeSalesQuote", emails(3), call_id="call-quote"))
    fake_openai.reply("Here's what it costs", replying, ": press Pay and start.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": ASK})
    while (event := rpc.event())["type"] != "approval.request":
        pass
    card = event["payload"]["card"]
    replying.wait_reached()
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE[:3]}, call_id="f"))
    fake_openai.reply("Found all 3.")

    assert decide(rpc, card, "approve")["status"] == "sending"
    replying.release()

    [line] = receipt_update(rpc, card["id"])["quote"]["receipt"]["lines"]
    assert (line["found"], line["quoted"]) == (3, 3)
    assert len(fake_blitz.looked_up) == 3
    assert output_of(fake_openai, "f")["found"] == 3
    assert charges(rpc) == [1_000] * 3


def test_stop_settles_the_quote_keeping_what_was_charged_and_the_receipt_says_it_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc, emails(6), ASK)
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE}, call_id="f"))
    third = Hold()
    fake_blitz.hold_after(2, third)
    decide(rpc, card, "approve")
    third.wait_reached()

    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert rpc.call("task.stop", {"task_id": task["id"]})["accepted"]
    # A recovery look later, the quote still waits for the lookup under way.
    time.sleep(0.7)
    assert rpc.call("balance.read")["held_micro_usd"] == 10_000
    third.release()

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]
    # The lookup under way when the rep pressed Stop is kept; nothing is asked after it.
    assert len(fake_blitz.looked_up) == 3
    assert receipt["stopped"] is True
    assert [(line["found"], line["quoted"]) for line in receipt["lines"]] == [(3, 6)]
    assert (receipt["charged_micro_usd"], receipt["returned_micro_usd"]) == (0, 10_000)
    assert charges(rpc) == [1_000] * 3
    assert rpc.call("balance.read")["held_micro_usd"] == 0


def test_a_failed_task_settles_its_quote_and_the_receipt_says_the_work_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc, emails(6), ASK)
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE[:2]}, call_id="f"))
    fake_openai.fail(400, "invalid_prompt", "The request was refused.")
    decide(rpc, card, "approve")

    receipt = receipt_update(rpc, card["id"])["quote"]["receipt"]

    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert task["status"] == "failed"
    assert receipt["stopped"] is True
    assert [(line["found"], line["quoted"]) for line in receipt["lines"]] == [(2, 6)]
    assert charges(rpc) == [1_000] * 2


def test_a_quote_whose_work_finished_says_nothing_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, card = paid_and_found(
        fake_openai, rpc, emails(2), ToolCall("FindProspectEmails", {"people": PEOPLE[:2]})
    )

    assert receipt_update(rpc, card["id"])["quote"]["receipt"]["stopped"] is False


def test_work_past_the_quote_stops_for_a_new_quote_and_refusing_it_keeps_what_was_found(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    session_id, card = propose(fake_openai, rpc, emails(2), ASK)
    find = {"name": "Your people", "people": PEOPLE[:3]}
    rest = {"who": "The one left", "lines": [{"step": "work_emails", "most": 1}]}
    fake_openai.reply(ToolCall("FindProspectEmails", find, call_id="f"))
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "The quote covered 2: here's one for the last."}),
        ToolCall("ProposeSalesQuote", rest, call_id="more"),
    )
    fake_openai.reply("")
    decide(rpc, card, "approve")
    events = rpc.events_until_complete(session_id=session_id)
    while events[-1]["payload"]["text"] != "The quote covered 2: here's one for the last.":
        events += rpc.events_until_complete(session_id=session_id)
    second = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    assert output_of(fake_openai, "f")["message"].endswith(
        "1 more is past what the quote covers: propose a new quote for the rest."
    )
    fake_openai.reply(ToolCall("ReadProspectList", {"list": "Your people"}, call_id="list"))
    fake_openai.reply("Kept the 2 found.")

    decide(rpc, second, "dismiss")
    replied(rpc, session_id, "Kept the 2 found.")

    rows = output_of(fake_openai, "list")["rows"]
    assert [row.get("email") for row in rows] == ["rep1@fintech1.com", "rep2@fintech2.com", None]
    assert fake_blitz.looked_up == [p["linkedin"] for p in PEOPLE[:2]]
    [line] = receipt_update(rpc, card["id"])["quote"]["receipt"]["lines"]
    assert (line["found"], line["quoted"], line["charged_micro_usd"]) == (2, 2, 2_000)
    balance = rpc.call("balance.read")
    assert (balance["available_micro_usd"], balance["held_micro_usd"]) == (GRANT, 0)
    assert [e["kind"] for e in balance["entries"]] == [
        "release",
        "charge",
        "charge",
        "hold",
        "grant",
    ]


def test_a_search_asking_for_more_than_the_quote_covers_finds_that_and_asks_for_a_new_quote(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    fake_blitz.companies(*(company(f"Fintech {n}") for n in range(1, 11)))
    plan = {"who": "US fintechs", "lines": [{"step": "companies", "most": 4}]}
    find = {"name": "US fintechs", "industries": ["Financial Services"], "most": 10}

    paid_and_found(fake_openai, rpc, plan, ToolCall("FindProspectCompanies", find, call_id="c"))

    assert [body["max_results"] for body in fake_blitz.bodies("/v2/search/companies")] == [4]
    found = output_of(fake_openai, "c")
    assert found["found"] == 4
    assert found["message"].endswith(
        "The Sales quote covered 4 companies, so it found no more: propose a new quote for the"
        " rest."
    )


@pytest.mark.parametrize("connect_after_completion", [False, True])
def test_a_lookup_the_last_process_was_asking_when_it_ended_is_uncharged_and_holds_nothing(
    fake_openai: FakeOpenAI,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
    connect_after_completion: bool,
) -> None:
    def engine() -> TestClient:
        return rep_client(
            create_app(
                openai=fake_openai.client(),
                clock=clock,
                blitz=fake_blitz.client(),
                restart_within=0,
            )
        )

    working = Hold()
    with engine() as client, client.websocket_connect("/ws") as socket:
        session_id, card = propose(fake_openai, Rpc(socket), emails(3), ASK)
        fake_openai.reply("Looking them up.", working)
        decide(Rpc(socket), card, "approve")
        working.wait_reached()
        # The process ends hard while one lookup inside the quote waits for Blitz's answer.
        with closing(connect()) as database:
            task = tasks.current(database, session_id)
            assert task is not None
            quote = sales_quotes.covering(database, task, "work_emails")
            assert quote is not None
            sales_quotes.ask(database, quote, 1, at=NOW)
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE[:3]}, call_id="f"))
    fake_openai.reply("Found all 3.")

    def recovered() -> bool:
        with closing(connect()) as database:
            latest = tasks.current(database, session_id)
            settled = find_card(database, card["id"])
            return bool(
                latest
                and latest.status == "completed"
                and settled
                and settled.outcome
                and settled.outcome.get("receipt")
            )

    # The task carries on at the next start, even if no desktop connects until it finishes.
    with engine() as client:
        if connect_after_completion:
            wait_until(recovered)
        with client.websocket_connect("/ws") as socket:
            rpc = Rpc(socket)
            receipt: Json | None = None

            def receipt_is_saved() -> bool:
                nonlocal receipt
                history = rpc.call("session.history", {"session_id": session_id})
                receipt = next(
                    (
                        part["card"]["quote"]["receipt"]
                        for message in history["messages"]
                        for part in message["parts"]
                        if part["kind"] == "approval" and part["card"]["id"] == card["id"]
                    ),
                    None,
                )
                return receipt is not None

            wait_until(receipt_is_saved)
            assert rpc.call("task.list", {"task_id": task.id})["tasks"][0]["status"] == "completed"
            assert output_of(fake_openai, "f")["looked_up"] == 3
            assert receipt is not None
            [line] = receipt["lines"]

    assert (line["found"], line["quoted"], line["charged_micro_usd"]) == (3, 3, 3_000)


def test_a_person_excluded_while_an_earlier_lookup_waits_is_never_looked_up(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_blitz: FakeBlitz
) -> None:
    from atlas.store.left_out import leave_out

    session_id, card = propose(fake_openai, rpc, emails(3), ASK)
    first = Hold()
    fake_blitz.hold_next(first)
    fake_openai.reply(ToolCall("FindProspectEmails", {"people": PEOPLE[:3]}, call_id="f"))
    fake_openai.reply("Finished the permitted lookups.")
    decide(rpc, card, "approve")
    first.wait_reached()
    with closing(connect()) as database:
        leave_out(database, name="Rep Number2", company="Fintech 2", now=NOW)
    first.release()
    replied(rpc, session_id, "Finished the permitted lookups.")

    assert fake_blitz.looked_up == [PEOPLE[n]["linkedin"] for n in (0, 2)]
    assert charges(rpc) == [1_000, 1_000]
    assert output_of(fake_openai, "f")["left_out"] == 1
