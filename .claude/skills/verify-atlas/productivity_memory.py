"""The scenarios of `productivity-engine.py` that script memory: what Atlas does with memory in a
chat (`memory-chat`: its UpdateMemory and RecallMemory calls, then its words), what the hourly
memory upkeep answers (`memory-upkeep`) and what the weekly Lessons review answers
(`lessons-review`), so a run drives the real writer, recall, upkeep and review with the model's
side scripted (features/what-atlas-knows.md, Memory through chat and the upkeep;
features/proactivity.md, The Lessons review). An upkeep pass or a review nobody scripted answers
with nothing (`quiet_upkeep`)."""

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, Protocol

from atlas.config import rep_timezone
from atlas.memory import lessons
from atlas.store import cards_log, lesson_rules
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_lessons_review_call, is_memory_upkeep_call


class Scripted(Protocol):
    """What these scenarios use of the engine fixture."""

    model: FakeOpenAI


def quiet_upkeep(model: FakeOpenAI) -> None:
    """An upkeep pass nobody scripted learns nothing, so the hour's job never fails for want of
    an answer."""
    model.fallback_reply(json.dumps({"learnings": []}), when=is_memory_upkeep_call)
    model.fallback_reply(json.dumps({"edits": [], "offer": None}), when=is_lessons_review_call)


def _chat(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next chat run carrying `words` makes each of `calls` (`{"tool", "args"}`), one a turn,
    then says `reply`. Only a run's call matches (one with tools): the title call carries the
    words too."""
    words = str(given["words"])

    def asked(body: dict[str, Any]) -> bool:
        return bool(body.get("tools")) and words in str(body.get("input"))

    calls = [(str(call["tool"]), dict(call["args"])) for call in given.get("calls", [])]
    for tool, args in calls:
        fixture.model.reply(ToolCall(tool, args), when=asked)
    fixture.model.reply(str(given.get("reply", "Done.")), when=asked)
    return {"queued": "memory-chat", "words": words, "calls": [tool for tool, _ in calls]}


def _upkeep(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next upkeep pass answers with `learnings`, each resting on the user's newest message
    holding its `in_message` (else its `words`); `quoted_id` answers that message's id in quotes,
    as a model may."""
    learnings = [_learning(each) for each in given["learnings"]]
    fixture.model.reply(json.dumps({"learnings": learnings}), when=is_memory_upkeep_call)
    return {"queued": "memory-upkeep", "message_ids": [each["message_id"] for each in learnings]}


def _learning(given: dict[str, Any]) -> dict[str, Any]:
    message = _message_holding(str(given.get("in_message") or given["words"]))
    return {
        "kind": given.get("kind", "fact"),
        "section": given.get("section", "facts"),
        "scope": given.get("scope", "always"),
        "change": given.get("change", "add"),
        "line": given["line"],
        "replaces": given.get("replaces"),
        "words": given["words"],
        "message_id": str(message) if given.get("quoted_id") else message,
        "inferred": bool(given.get("inferred", False)),
        "about": given.get("about"),
        "about_kind": given.get("about_kind"),
    }


def _message_holding(words: str) -> int:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT id FROM messages WHERE role = 'user' AND content LIKE ? ORDER BY id DESC",
            (f"%{words}%",),
        ).fetchone()
    if row is None:
        raise ValueError(f"No message of the user's holds: {words}")
    return int(row[0])


def _lessons_review(fixture: Scripted, given: dict[str, Any]) -> dict[str, object]:
    """The next Lessons review answers with one `add` to `section` saying `words` when given (an
    `update` of the lesson `replaces` names, when given), citing every card the review will show
    whose thread starts with `threads` (the ids it gives them now: c1, c2, ...), and with `offer`
    when given: `{"kind", "threads", "line", "what"}`,
    citing the cards whose thread starts with its own `threads`. Run it with `verify exec uv run
    atlas lessons review`."""
    now = datetime.now(UTC)
    with closing(connect()) as database:
        lines = cards_log.lines(
            database, (now - lesson_rules.WINDOW).timestamp(), now.timestamp() + 1
        )
    material = lesson_rules.prepare(
        lines, lessons.read(), lessons.removed_by_user(), zone=rep_timezone() or UTC, now=now
    )

    def on(threads: str) -> list[str]:
        return [
            short
            for short, line in material.cards.items()
            if (line.started.thread or "").startswith(threads)
        ]

    cited = on(str(given["threads"])) if given.get("words") else []
    edits = (
        [
            {
                "op": "update" if given.get("replaces") else "add",
                "section": given.get("section", "bring_less"),
                "line": given.get("replaces"),
                "words": given["words"],
                "cards": cited,
                "why": given.get("why", "These were seen and left on every thread."),
            }
        ]
        if given.get("words")
        else []
    )
    offer = given.get("offer")
    answered = None
    if isinstance(offer, dict):
        answered = {
            "kind": offer["kind"],
            "line": offer.get("line"),
            "what": offer.get("what"),
            "cards": on(str(offer["threads"])),
        }
    fixture.model.reply(
        json.dumps({"edits": edits, "offer": answered}), when=is_lessons_review_call
    )
    return {
        "queued": "lessons-review",
        "cards": cited,
        "offer_cards": answered["cards"] if answered else [],
    }


SCENARIOS = {
    "memory-chat": _chat,
    "memory-upkeep": _upkeep,
    "lessons-review": _lessons_review,
}
