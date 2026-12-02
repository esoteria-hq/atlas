"""A draft on Needs you is one the user can still usefully send: it ends with its card, once the
card's moment has passed (`card_expiry`), and a draft whose work was stopped, so it can never go,
leaves Needs you on the next end-time pass, the ones older releases left among them
(.scratch/card-lifecycle/spec.md; live 2026-11-11, a draft to Phil pending 342 hours after its
card was withdrawn). A chat's draft, and one made in the user's discussion of a card, keep a
chat's rules, and a draft the user brought back stays."""

from contextlib import closing
from datetime import timedelta
from typing import Any

from atlas import config
from atlas.store import approvals, card_moments, execution_attention, tasks
from atlas.store.db import connect
from tests.api.card_drafts import a_card_with_a_draft, a_draft_by
from tests.api.document_records import discussion_of, work
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import until

# The end-time pass runs at most this often (`api.card_endings.EVERY`).
PASS = timedelta(minutes=6)
# What the user reads on a card that ended because the work that prepared it was stopped.
WORK_STOPPED = "Its work stopped, so this ended with it. Nothing was sent or done."


def a_draft_on_its_card(
    clock: MovableClock, useful_for: timedelta | None = None
) -> tuple[str, str]:
    """A ready-to-approve card of Atlas's own work on its Open item, shown now, its work waiting
    on a reply to Olivia offering times; useful for `useful_for` when given: (card, draft)."""
    card, made, _ = a_card_with_a_draft(clock.now)
    if useful_for is not None:
        with closing(connect()) as database:
            until_at = (clock.now + useful_for).timestamp()
            card_moments.keep(database, card, until_at, "before the 16:00 slot")
            database.commit()
    return card, made


def stop(task_id: str) -> None:
    with closing(connect()) as database:
        database.execute(
            "UPDATE tasks SET status='stopped',stop_requested=1 WHERE id=?", (task_id,)
        )
        database.commit()


def waiting(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("approval.list")["cards"]]


def review(rpc: Rpc, card: str, draft: str) -> Any:
    """The draft as the card shows it to the user."""
    reviews = rpc.call("execution.get", {"task_id": card})["card"]["reviews"]
    return next(each for each in reviews if each["id"] == draft)


def status(draft: str) -> str:
    with closing(connect()) as database:
        found = approvals.find_card(database, draft)
    assert found is not None
    return found.status


def test_a_draft_whose_card_was_withdrawn_after_its_work_stopped_leaves_needs_you(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    card, made = a_draft_on_its_card(clock)
    # Its work was stopped first, and the card withdrawn later by a release that let go only of
    # the work its withdraw stopped itself, as Phil's was: a draft older releases left.
    stop(card)
    with closing(connect()) as database:
        execution_attention.withdraw(
            database, card, clock.now.timestamp(), "The policy lapsed on 31 October."
        )
    assert made in waiting(rpc)

    clock.now += PASS

    until(lambda: made not in waiting(rpc))
    assert status(made) == "dismissed"


def test_a_draft_whose_work_stopped_leaves_needs_you_though_its_card_never_showed(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    card, made = a_draft_on_its_card(clock)
    with closing(connect()) as database:
        database.execute("UPDATE execution_cards SET visible=0 WHERE task_id=?", (card,))
        database.commit()
    stop(card)

    clock.now += PASS

    until(lambda: status(made) == "dismissed")
    assert made not in waiting(rpc)


def test_a_card_whose_work_stopped_ends_saying_so_in_words_for_any_card(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    card, made = a_draft_on_its_card(clock)
    stop(card)

    clock.now += PASS

    until(lambda: status(made) == "dismissed")
    # The same pass ends a held action's or a money card of stopped work, so it never says draft.
    ended = review(rpc, card, made)
    assert (ended["status"], ended["problem"]) == ("dismissed", WORK_STOPPED)


def test_a_draft_whose_moment_passed_ends_with_its_card_and_leaves_needs_you(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    card, made = a_draft_on_its_card(clock, useful_for=timedelta(minutes=30))
    assert made in waiting(rpc)

    clock.now += timedelta(minutes=30) + PASS

    until(lambda: made not in waiting(rpc))
    assert status(made) == "dismissed"
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"]


def test_a_draft_still_in_its_moment_stays_on_needs_you(rpc: Rpc, clock: MovableClock) -> None:
    config.save_rep_timezone("UTC")
    card, made = a_draft_on_its_card(clock, useful_for=timedelta(hours=3))
    passed = a_draft_on_its_card(clock, useful_for=timedelta(minutes=30))[1]

    clock.now += timedelta(minutes=30) + PASS

    until(lambda: passed not in waiting(rpc))
    assert made in waiting(rpc)
    assert status(made) == "pending"
    assert rpc.call("execution.get", {"task_id": card})["card"]["withdrawn_reason"] is None


def test_a_draft_the_user_brought_back_after_its_card_was_dismissed_stays(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    card, made = a_draft_on_its_card(clock)
    fake_openai.reply("The user discarded the reply to Olivia.")
    rpc.call("approval.decide", {"approval_id": made, "decision": "dismiss"})
    rpc.call("execution.attention", {"task_id": card, "action": "dismiss"})
    rpc.call("trail.bring_back", {"card": "approval", "id": made})
    assert made in waiting(rpc)
    # A draft of stopped work, which the pass ends, shows the pass ran.
    other, ended = a_draft_on_its_card(clock)
    stop(other)

    clock.now += PASS

    until(lambda: status(ended) == "dismissed")
    assert made in waiting(rpc)


def test_a_chats_draft_and_one_made_in_the_users_discussion_of_a_card_stay(
    rpc: Rpc, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    card, _ = a_draft_on_its_card(clock)
    chat = work("chat", "Reply to Gwen", clock.now)
    with closing(connect()) as database:
        discussed_card = tasks.find(database, card)
    assert discussed_card is not None
    discussion = discussion_of(discussed_card, clock.now)
    now = clock.now.timestamp()
    with closing(connect()) as database:
        chats = a_draft_by(database, chat, "gwen@ashby.example", "Re: Board pack", "Gwen,", now)
        discussed = a_draft_by(
            database, discussion, "olivia@tessellate.example", "Re: One-pager", "Olivia,", now
        )
        database.commit()
    # Each turn was stopped, as a chat's Stop does; a chat's drafts never expire.
    stop(chat.id)
    stop(discussion.id)
    other, ended = a_draft_on_its_card(clock)
    stop(other)

    clock.now += PASS

    until(lambda: status(ended) == "dismissed")
    assert {chats, discussed} <= set(waiting(rpc))
