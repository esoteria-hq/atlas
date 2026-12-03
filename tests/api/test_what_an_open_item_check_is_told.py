"""What an Open item's Next check is told when it comes due: an ordinary Wake-up's prompt, its first
message Atlas's own words naming the item, why it is due and what to do by whose move it is
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

from datetime import UTC, datetime

from tests.api.atlas_card_results import RESULT
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.rpc import Rpc
from tests.api.test_a_due_next_check_starts_a_wake_up import is_check, wait_until
from tests.api.tracked_items import TRACKED
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent
from tests.outside_words import outside_words

# The run section of a check routine's run of the release before.
OLD_RUN = "\n## Open item check\n"


def test_a_due_next_check_is_told_its_item_and_how_to_act_on_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    due = clock().timestamp() + 3600
    item = perform(fake_openai, rpc, session, {**TRACKED, "check_at": due})["item"]["id"]
    into_an_ask_box(session)
    fake_openai.reply(ToolCall("PublishResultCard", RESULT), when=is_check)
    fake_openai.reply("Shown.", when=is_check)

    clock.now = datetime.fromtimestamp(due + 60, UTC)
    wait_until(lambda: any(is_check(body) for body in fake_openai.requests))

    body = next(body for body in fake_openai.requests if is_check(body))
    told, opening = prompt_sent(body), str(conversation(body)[0]["content"])
    assert "## Looking into a change" in told and OLD_RUN not in told
    assert "Not a message from the user" in opening.split("\n")[0]
    for line in (
        f"This run follows up Open item {item}.",
        "Read its sources for the current state first",
        "act on whose move it is, then write its Next check",
        "when nothing changed, finish quietly",
    ):
        assert line in opening, line
    assert outside_words(told) == []
