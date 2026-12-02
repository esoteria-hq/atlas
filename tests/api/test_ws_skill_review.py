"""The weekly skill review (docs/adr/2026-11-26-the-skill-review-saves-skills-itself.md): once a
week Atlas looks back over what the user asked it for and saves a skill itself, as Grok Bot saves
one: a new one for work asked for three or more times, or an update to one of the user's own
skills they kept correcting. No card ever waits on the user: What Atlas did records it in plain
words with no word of skills, and its Undo puts the skill back as it was while nobody changed it
since. A suggestion code can't stand behind saves nothing, and a week with too little to look at
makes no model call. A "Save as a skill?" card made before still saves on its press."""

import base64
import json
import time
import uuid
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.api import skill_review as skill_review_api
from atlas.approvals import skill_suggestions
from atlas.skills import management
from atlas.store import approvals as cards
from atlas.store import jobs, sessions, skill_review
from atlas.store.db import connect, transaction
from tests.api.rpc import Json, Rpc
from tests.api.slack_cards import decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_skill_review_call
from tests.waits import HANG_GUARD

SUMMARY_BODY = "# Steps\n1. Pull the account's open deals and last touch from the CRM.\n2. ..."
WHY = "You asked for this before three renewal calls this week."
PIPELINE = "weekly-pipeline-email"
FIRST_STEPS = "# Steps\n1. List the open deals."
BETTER_STEPS = "# Steps\n1. List the open deals with their close dates."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"memory_upkeep", "skill_review"}}


def wait_until(happened: Any, what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        assert time.monotonic() < deadline, f"{what} did not happen"
        time.sleep(0.02)


def reviewed_at() -> float | None:
    """When the skill review's job last ran."""
    with closing(connect()) as database:
        return jobs.last_started(database, skill_review.JOB)


def reviewed(clock: MovableClock) -> None:
    wait_until(lambda: reviewed_at() == clock.now.timestamp(), "the skill review's look")


def asks(fake_openai: FakeOpenAI, rpc: Rpc, *texts: str, skill: str | None = None) -> str:
    """A chat in which the user says `texts`, Atlas loading `skill` first when one is given."""
    session = rpc.call("session.create")["session_id"]
    for text in texts:
        if skill:
            fake_openai.reply(ToolCall("Skill", {"name": skill}))
        fake_openai.reply("Done.")
        rpc.submit(session, text)
    return session


def suggestion(action: str, name: str, requests: list[str], **more: str) -> Json:
    return {
        "action": action,
        "name": name,
        "description": more.get("description", "Use this before a renewal call."),
        "body": more.get("body", SUMMARY_BODY),
        "why": more.get("why", WHY),
        "called": more.get("called", ""),
        "requests": requests,
    }


def skill_cards(rpc: Rpc) -> list[Json]:
    """Every skill card the user's lists hold, those waiting and the recent receipts Needs you
    shows under them."""
    listed = rpc.call("approval.list", {"include_recent": True})["cards"]
    return [card for card in listed if card["kind"] == "skill.save"]


def skill_records(rpc: Rpc) -> list[Json]:
    """What Atlas did's records of the skills Atlas saved, newest first."""
    return [r for r in rpc.call("trail.list")["records"] if r["origin"] == "skill.save"]


def own_skill(name: str, body: str, **more: str) -> None:
    about = "Use this for the Monday pipeline email."
    text = f'---\nname: {name}\ndescription: "{about}"\n---\n\n{body}\n'
    files = {"SKILL.md": text, **more}
    management.install({each: base64.b64encode(t.encode()).decode() for each, t in files.items()})


def folder(home: Path, name: str) -> dict[str, str]:
    """A skill's files as they are on disk, by name."""
    root = home / "skills" / name
    return {p.name: p.read_text() for p in sorted(root.iterdir())} if root.exists() else {}


def corrected_twice(fake_openai: FakeOpenAI, rpc: Rpc) -> list[str]:
    return [
        asks(
            fake_openai,
            rpc,
            "Write the Monday pipeline email",
            "Add the close dates",
            skill=PIPELINE,
        )
        for _ in range(2)
    ]


def undo(rpc: Rpc, record: Json) -> Json:
    return rpc.call("trail.undo", {"id": record["id"], "request_key": uuid.uuid4().hex})


def test_work_asked_for_three_times_is_learned_at_once_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    reviewed(clock)
    asked = [
        asks(fake_openai, rpc, f"Make me a one-page account summary for {name} before the renewal")
        for name in ("Acme", "Globex", "Initech")
    ]
    fake_openai.reply(
        {"suggestions": [suggestion("save", "Renewal account summary", asked)]},
        when=is_skill_review_call,
    )

    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas learned")

    saved = (isolated_home / "skills" / "renewal-account-summary" / "SKILL.md").read_text()
    assert SUMMARY_BODY in saved and "Use this before a renewal call." in saved
    [record] = skill_records(rpc)
    assert record["text"] == "Learned how to do “Renewal account summary”"
    assert record["detail"] == WHY, "its About line is why Atlas saved it"
    assert record["by"] == {"kind": "own", "name": None}
    assert (record["done_for_you"], record["out"], record["answer"]) == (True, False, False)
    assert record["went_without_card"] is False, "never one of Home's Results"
    assert record["undo"] == "offered"
    assert skill_cards(rpc) == [], "nothing waits on Needs you, nor shows there as decided"
    assert "approval.update" not in [event["type"] for event in rpc.received()]
    [review] = [body for body in fake_openai.side_requests if is_skill_review_call(body)]
    assert "Make me a one-page account summary for Initech" in review["input"][0]["content"]
    assert "which customer, which deal" in review["instructions"], "one chat's details stay out"


def test_a_skill_the_user_kept_correcting_is_improved_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    own_skill(PIPELINE, FIRST_STEPS)
    reviewed(clock)
    corrected = corrected_twice(fake_openai, rpc)
    fake_openai.reply(
        {"suggestions": [suggestion("update", PIPELINE, corrected, body=BETTER_STEPS)]},
        when=is_skill_review_call,
    )

    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas improved")

    assert BETTER_STEPS in (isolated_home / "skills" / PIPELINE / "SKILL.md").read_text()
    [record] = skill_records(rpc)
    assert record["text"] == "Improved how to do “Weekly pipeline email”"
    assert (record["detail"], record["undo"]) == (WHY, "offered")
    assert skill_cards(rpc) == []


def test_a_why_that_speaks_of_skills_is_never_shown_to_the_user(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # Live run 2026-11-25-19-49-18-70125: an About line read "Two of the three runs had no saved
    # skill to follow". The app never shows skills.
    reviewed(clock)
    asked = [asks(fake_openai, rpc, f"Recap my call with {name}") for name in ("A", "B", "C")]
    why = "Two of the three runs had no saved skill to follow."
    fake_openai.reply(
        {"suggestions": [suggestion("save", "call-recap", asked, why=why)]},
        when=is_skill_review_call,
    )

    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas learned")

    [record] = skill_records(rpc)
    assert record["detail"] is None
    [review] = [body for body in fake_openai.side_requests if is_skill_review_call(body)]
    assert "never says skill or recipe" in review["instructions"]


def test_undo_forgets_a_new_skill_and_a_second_undo_changes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    reviewed(clock)
    asked = [asks(fake_openai, rpc, f"Summarise {name}'s renewal") for name in ("A", "B", "C")]
    fake_openai.reply(
        {"suggestions": [suggestion("save", "renewal-account-summary", asked)]},
        when=is_skill_review_call,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas learned")
    [record] = skill_records(rpc)

    first = undo(rpc, record)

    assert first == {"undone": True, "said": "Atlas forgot how to do “Renewal account summary”."}
    assert folder(isolated_home, "renewal-account-summary") == {}
    [undone] = skill_records(rpc)
    assert undone["undo"] == "undone", "no second Undo is offered"
    # Live run 2026-11-25-20-14-13-87321: ", then undone" at the row's end was cut off beside
    # the open receipt, and the About line still said the layout now comes out the same.
    assert undone["text"] == "Undone: learned how to do “Renewal account summary”"
    assert undone["detail"] == "Atlas forgot how to do “Renewal account summary”."

    second = undo(rpc, record)

    assert second == {"undone": True, "said": "That was undone already."}
    assert folder(isolated_home, "renewal-account-summary") == {}
    assert skill_records(rpc) == [undone]


def test_undo_puts_an_improved_skill_back_exactly_as_it_was(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    own_skill(PIPELINE, FIRST_STEPS, **{"reference.md": "Close dates live in the CRM.\n"})
    before = folder(isolated_home, PIPELINE)
    reviewed(clock)
    corrected = corrected_twice(fake_openai, rpc)
    fake_openai.reply(
        {"suggestions": [suggestion("update", PIPELINE, corrected, body=BETTER_STEPS)]},
        when=is_skill_review_call,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas improved")
    assert folder(isolated_home, PIPELINE) != before
    [record] = skill_records(rpc)

    answered = undo(rpc, record)

    assert answered == {
        "undone": True,
        "said": "Atlas does “Weekly pipeline email” as it did before.",
    }
    assert folder(isolated_home, PIPELINE) == before
    assert undo(rpc, record)["said"] == "That was undone already."
    assert folder(isolated_home, PIPELINE) == before
    [undone] = skill_records(rpc)
    assert undone["undo"] == "undone"
    assert undone["text"] == "Undone: improved how to do “Weekly pipeline email”"
    assert undone["detail"] == "Atlas does “Weekly pipeline email” as it did before."


def test_what_atlas_learned_is_named_in_the_users_words_hyphens_kept(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    # Live run 2026-11-25-20-14-13-87321: renewal-one-pager read "Renewal one pager".
    reviewed(clock)
    asked = [asks(fake_openai, rpc, f"Renewal one-pager for {name}") for name in ("A", "B", "C")]
    fake_openai.reply(
        {
            "suggestions": [
                suggestion("save", "renewal-one-pager", asked, called="Renewal one-pager")
            ]
        },
        when=is_skill_review_call,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas learned")

    [record] = skill_records(rpc)
    assert record["text"] == "Learned how to do “Renewal one-pager”"
    assert undo(rpc, record)["said"] == "Atlas forgot how to do “Renewal one-pager”."
    [review] = [body for body in fake_openai.side_requests if is_skill_review_call(body)]
    assert (
        "called"
        in review["text"]["format"]["schema"]["properties"]["suggestions"]["items"]["required"]
    )


def test_a_name_that_speaks_of_skills_is_never_shown(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    reviewed(clock)
    asked = [asks(fake_openai, rpc, f"Recap my call with {name}") for name in ("A", "B", "C")]
    fake_openai.reply(
        {"suggestions": [suggestion("save", "call-recap", asked, called="Call recap skill")]},
        when=is_skill_review_call,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas learned")

    [record] = skill_records(rpc)
    assert record["text"] == "Learned how to do “Call recap”"


def test_undo_changes_nothing_when_the_skill_changed_since(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    own_skill(PIPELINE, FIRST_STEPS)
    reviewed(clock)
    corrected = corrected_twice(fake_openai, rpc)
    fake_openai.reply(
        {"suggestions": [suggestion("update", PIPELINE, corrected, body=BETTER_STEPS)]},
        when=is_skill_review_call,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas improved")
    [record] = skill_records(rpc)
    mine = f'---\nname: {PIPELINE}\ndescription: "Mine."\n---\n\n# My own steps\n'
    (isolated_home / "skills" / PIPELINE / "SKILL.md").write_text(mine)

    answered = undo(rpc, record)

    assert answered == {
        "undone": False,
        "said": "It changed since Atlas saved it, so Undo left it as it is.",
    }
    assert folder(isolated_home, PIPELINE) == {"SKILL.md": mine}
    [still] = skill_records(rpc)
    assert still["undo"] == "offered"


def test_an_update_to_a_skill_changed_during_the_review_saves_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    own_skill(PIPELINE, FIRST_STEPS)
    reviewed(clock)
    corrected = corrected_twice(fake_openai, rpc)
    mine = f'---\nname: {PIPELINE}\ndescription: "Mine."\n---\n\n# My own steps\n'

    def the_user_rewrites_it_meanwhile(body: dict[str, Any]) -> bool:
        if not is_skill_review_call(body):
            return False
        (isolated_home / "skills" / PIPELINE / "SKILL.md").write_text(mine)
        return True

    fake_openai.reply(
        {"suggestions": [suggestion("update", PIPELINE, corrected, body=BETTER_STEPS)]},
        when=the_user_rewrites_it_meanwhile,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas couldn't improve")

    assert folder(isolated_home, PIPELINE) == {"SKILL.md": mine}
    [record] = skill_records(rpc)
    assert record["text"] == "Couldn't improve how to do “Weekly pipeline email”"
    assert record["detail"] == "Didn't go: It changed since Atlas read it, so nothing was saved."
    assert record["undo"] is None
    assert skill_cards(rpc) == [], "never a stuck card on Needs you"


def test_a_suggestion_resting_on_too_few_requests_saves_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    reviewed(clock)
    asked = [asks(fake_openai, rpc, f"Summarise {name}'s account") for name in ("Acme", "Globex")]
    fake_openai.reply(
        {"suggestions": [suggestion("save", "account-summary", [*asked, "not-a-request"])]},
        when=is_skill_review_call,
    )

    clock.now += timedelta(days=7)
    reviewed(clock)
    wait_until(
        lambda: any(is_skill_review_call(body) for body in fake_openai.side_requests),
        "the review's call",
    )
    time.sleep(0.3)

    assert skill_records(rpc) == []
    assert folder(isolated_home, "account-summary") == {}


def test_a_week_with_one_request_makes_no_model_call(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    reviewed(clock)
    asks(fake_openai, rpc, "Summarise Acme's account")

    clock.now += timedelta(days=7)
    reviewed(clock)
    time.sleep(0.3)

    assert not any(is_skill_review_call(body) for body in fake_openai.side_requests)


def review_material(fake_openai: FakeOpenAI) -> Json:
    [review] = [body for body in fake_openai.side_requests if is_skill_review_call(body)]
    return json.loads(review["input"][0]["content"])


def test_a_failed_step_of_atlas_s_own_records_is_neither_read_nor_counted(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    own_skill(PIPELINE, "# Steps\n1. List the open deals.")
    reviewed(clock)
    plain = asks(fake_openai, rpc, "Summarise Acme's account")
    kept = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("Skill", {"name": PIPELINE}))
    fake_openai.reply(ToolCall("UpdateOpenItems", {"action": "write", "id": "new"}))
    fake_openai.reply(ToolCall("SendToUser", {"content": "Here is your email.", "end_turn": True}))
    rpc.submit(kept, "Write the Monday pipeline email")
    fake_openai.reply({"suggestions": []}, when=is_skill_review_call)

    clock.now += timedelta(days=7)
    wait_until(
        lambda: any(is_skill_review_call(body) for body in fake_openai.side_requests),
        "the review's call",
    )

    first, second = review_material(fake_openai)["requests"]
    assert (first["id"], second["id"]) == (plain, kept), "nothing the user could see fell short"
    assert second["went_wrong"] == []
    assert second["the_chat"] == [
        "user: Write the Monday pipeline email",
        f"skill loaded: {PIPELINE}",
        "Atlas: Here is your email.",
    ]


def test_the_review_reads_each_chat_as_it_went_and_the_ones_where_a_skill_fell_short_first(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    own_skill(PIPELINE, "# Steps\n1. List the open deals.")
    reviewed(clock)
    plain = asks(fake_openai, rpc, "Summarise Acme's account")
    fell_short = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("Skill", {"name": PIPELINE}))
    fake_openai.reply(ToolCall("SetStatus", {"status": "is writing the pipeline email"}))
    fake_openai.reply(ToolCall("SearchRolodex", {"words": "Acme"}))
    dynamic = {"namespace": "atlas", "toolName": "SearchRolodex", "arguments": {"words": "Globex"}}
    fake_openai.reply(ToolCall("CallDynamicTool", dynamic))
    fake_openai.reply(ToolCall("crm_lookup", {"company": "Acme"}))
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "Here is your pipeline email: 3 open deals.", "end_turn": True},
        )
    )
    rpc.submit(fell_short, "Write the Monday pipeline email")
    history = rpc.call("session.history", {"session_id": fell_short})["messages"]
    [asked] = [message["id"] for message in history if message["role"] == "rep"]
    rpc.call("reply.rate", {"session_id": fell_short, "message_id": asked, "rating": "down"})
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Added the close dates.", "end_turn": True})
    )
    rpc.submit(fell_short, "Add the close dates to each deal")
    fake_openai.reply({"suggestions": []}, when=is_skill_review_call)

    clock.now += timedelta(days=7)
    wait_until(
        lambda: any(is_skill_review_call(body) for body in fake_openai.side_requests),
        "the review's call",
    )

    first, second = review_material(fake_openai)["requests"]
    assert (first["id"], second["id"]) == (fell_short, plain), "a skill that fell short comes first"
    assert first["skills_loaded"] == [PIPELINE]
    assert first["went_wrong"] == ["thumbs down on a reply", "a step failed"]
    chat: list[str] = first["the_chat"]
    assert chat[0] == "user: Write the Monday pipeline email"
    assert chat[1] == f"skill loaded: {PIPELINE}"
    assert chat[2] == "step: Looked up Acme in your Rolodex", "a step in plain words"
    assert chat[3] == "step: Looked up Globex in your Rolodex", (
        "a dynamic call as the tool it calls"
    )
    assert chat[4].startswith(
        "step failed: Worked on your ask (Tool 'crm_lookup' does not exist."
    ), "a failed step in plain words, with what its result said"
    assert chat[5] == "Atlas: Here is your pipeline email: 3 open deals."
    assert chat[6] == "user: Add the close dates to each deal"
    assert chat[7] == "Atlas: Added the close dates."
    assert not any("SetStatus" in line or "writing the pipeline" in line for line in chat), (
        "the Status line is Atlas's own bookkeeping"
    )
    assert second["went_wrong"] == []
    assert second["the_chat"][0] == "user: Summarise Acme's account"


def test_past_the_weeks_reading_a_chat_is_read_by_the_users_first_words(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    own_skill(PIPELINE, "# Steps\n1. List the open deals.")
    reviewed(clock)
    detail = "Cover the open deals, the last touch and the renewal risk. " * 8
    words = [f"Summarise {name}'s account. {detail}" for name in ("Acme", "Globex")]
    plain = [asks(fake_openai, rpc, said) for said in words]
    fell_short = asks(
        fake_openai, rpc, "Write the Monday pipeline email", "Add the close dates", skill=PIPELINE
    )
    fake_openai.reply({"suggestions": []}, when=is_skill_review_call)
    # Room for the short chat where the skill fell short, read whole, and none for a long one.
    monkeypatch.setattr(skill_review_api, "_WEEK_CHARS", 700)

    clock.now += timedelta(days=7)
    wait_until(
        lambda: any(is_skill_review_call(body) for body in fake_openai.side_requests),
        "the review's call",
    )

    first, *rest = review_material(fake_openai)["requests"]
    assert first["id"] == fell_short and "the_user_wrote" not in first
    assert first["the_chat"][:2] == [
        "user: Write the Monday pipeline email",
        f"skill loaded: {PIPELINE}",
    ]
    assert [request["id"] for request in rest] == plain
    for request, said in zip(rest, words, strict=True):
        assert "the_chat" not in request
        assert request["the_user_wrote"] == [said]


def test_an_update_saves_one_header_whatever_the_model_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    own_skill(PIPELINE, FIRST_STEPS)
    reviewed(clock)
    corrected = [
        asks(fake_openai, rpc, "Write the pipeline email", "Add close dates", skill=PIPELINE)
        for _ in range(2)
    ]
    answered = f"---\nname: {PIPELINE}\ndescription: Mine.\n---\n\n# Steps\n1. With close dates."
    fake_openai.reply(
        {"suggestions": [suggestion("update", PIPELINE, corrected, body=answered)]},
        when=is_skill_review_call,
    )
    clock.now += timedelta(days=7)
    wait_until(lambda: skill_records(rpc), "the record of what Atlas improved")

    [skill] = review_material(fake_openai)["your_skills"]
    assert skill["recipe"] == FIRST_STEPS + "\n", "read without its header"
    saved = (isolated_home / "skills" / PIPELINE / "SKILL.md").read_text()
    assert saved.count("---\n") == 2 and saved.endswith("# Steps\n1. With close dates.\n")


def card_made_before(
    rpc: Rpc, action: str, name: str, body: str, version: str | None = None
) -> Json:
    """A "Save as a skill?" card the review made before it saved skills itself, still waiting
    on Needs you, as the user's lists show it."""
    payload: dict[str, Any] = {
        "action": action,
        "name": name,
        "description": "Use this before a renewal call.",
        "body": body,
        "why": WHY,
        "version": version,
    }
    with closing(connect()) as database:
        session_id = uuid.uuid4().hex
        sessions.create_session(database, session_id, source="job", model="m", now=time.time())
        card = cards.create_card(
            database,
            session_id=session_id,
            tool_call_id=uuid.uuid4().hex,
            connection_id=None,
            account="Atlas",
            kind="skill.save",
            payload=payload,
            summary=skill_suggestions.summary(payload),
            now=time.time(),
        )
        heading = "Save as a skill?" if action == "save" else "Update this skill?"
        cards.set_heading(database, card.id, heading)
    [shown] = [each for each in skill_cards(rpc) if each["id"] == card.id]
    return shown


def test_a_save_as_a_skill_card_made_before_still_saves_on_its_press(
    rpc: Rpc, isolated_home: Path
) -> None:
    card = card_made_before(rpc, "save", "renewal-account-summary", SUMMARY_BODY)
    assert (card["status"], card["yes_word"]) == ("pending", "Save skill")

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert SUMMARY_BODY in folder(isolated_home, "renewal-account-summary")["SKILL.md"]
    [record] = skill_records(rpc)
    assert record["text"] == "Learned how to do “Renewal account summary”"
    assert (record["by"]["kind"], record["done_for_you"], record["undo"]) == ("yes", True, None)


def test_an_update_card_made_before_saves_nothing_over_a_skill_changed_since(
    rpc: Rpc, isolated_home: Path
) -> None:
    own_skill(PIPELINE, FIRST_STEPS)
    version = skill_suggestions.version_of(PIPELINE)
    card = card_made_before(rpc, "update", PIPELINE, "# Steps\n1. New.", version=version)
    mine = f'---\nname: {PIPELINE}\ndescription: "Mine."\n---\n\n# My own steps\n'
    (isolated_home / "skills" / PIPELINE / "SKILL.md").write_text(mine)

    decide(rpc, card, "approve")

    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "failed"
    assert "changed since" in settled["problem"]
    assert folder(isolated_home, PIPELINE) == {"SKILL.md": mine}


def test_a_new_skill_saved_once_is_never_suggested_again_and_an_update_kept_may_be() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "s", source="job", model="m", now=0)
        for name, action, status, undone in (
            ("renewal-account-summary", "save", "dismissed", False),
            (PIPELINE, "update", "sent", False),
            ("call-notes", "update", "dismissed", False),
            ("weekly-forecast", "update", "sent", True),
        ):
            payload: dict[str, Any] = {"action": action, "name": name}
            card = cards.create_card(
                database,
                session_id="s",
                tool_call_id=name,
                connection_id=None,
                account="Atlas",
                kind="skill.save",
                payload=payload,
                summary="s",
                now=0,
            )
            with transaction(database):
                database.execute("UPDATE approvals SET status = ? WHERE id = ?", (status, card.id))
            if undone:
                cards.mark_undone(database, card.id, now=0)

        assert skill_review.offered(database) == {
            ("save", "renewal-account-summary"),
            ("update", "call-notes"),
            ("update", "weekly-forecast"),
        }, "an update the user undid isn't saved again"
