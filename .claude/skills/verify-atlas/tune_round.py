"""An area's Tune check run by the hourly round, for `productivity-engine.py` (features/work.md,
A Tune check's question): the round finds the check's Open item needing work now and starts a
Wake-up for it, which asks the user one question. Save the area's Tune on its page first.

- `tune-round` keeps the Open item a check of the area's found (`{"area": "marketing"}`), scripts
  the round and the Wake-up, and runs one round now. It answers the item's id.

Rounds never run in the fixture on their own: like the tidy-up (`stale_drafts`), the engine's round
tick waits until a scenario asks, then runs that minute's round at once."""

import logging
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from typing import Any, Protocol, cast

from atlas import config
from atlas.api import rounds
from atlas.store import coordinator_reports, heartbeat_file, open_items
from atlas.store import rounds as kept_rounds
from atlas.store.db import connect
from atlas.work_areas import WorkArea
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent

QUESTION = "Fieldline cut its Pro price to $39. Should Atlas draft a reply post?"
_ASKED: list[bool] = []
# The engine's own work this adds to the fixture's: rounds, each only when `tune-round` asks.
OWN_WORK = frozenset({"rounds"})
logger = logging.getLogger(__name__)


class Round(Protocol):
    model: FakeOpenAI


def rounds_on_demand() -> None:
    """Change the engine's round for the whole process, so only the fixture engine's own process
    (`app_factory`) calls it: a test building a Fixture keeps the engine's rounds."""
    def tick(self: rounds.Rounds, now: float) -> None:
        if not _ASKED:
            return
        zone = config.rep_timezone() or UTC
        slot = datetime.fromtimestamp(now, zone).replace(second=0, microsecond=0)
        settings = config.proactivity_settings().rounds
        if rounds._round(self._agent, self._database, self._devices, settings, slot, now):  # pyright: ignore[reportPrivateUsage]
            _ASKED.clear()
        elif len(_ASKED) == 1:
            _ASKED.append(True)
            logger.warning("The asked round waits: %s", rounds_waiting(self._database))

    rounds.Rounds.tick = tick  # pyright: ignore[reportAttributeAccessIssue] - the fixture's own
    # The fixture runs no morning brief (`run_briefs=False`), which the day's first round waits on.
    rounds._morning_settled = lambda _brief, _now: True  # pyright: ignore[reportPrivateUsage]


def rounds_waiting(database: sqlite3.Connection) -> str:
    return (
        f"round at work {kept_rounds.at_work(database)}, "
        f"Coordinator working {coordinator_reports.working(database)}"
    )


def _is_round(body: dict[str, Any]) -> bool:
    return "# Doing rounds" in prompt_sent(body)


def _tune_round(fixture: Round, given: dict[str, Any]) -> dict[str, object]:
    area = cast(WorkArea, str(given.get("area", "marketing")))
    check = next((each for each in heartbeat_file.kept() if each.area == area), None)
    if check is None:
        raise ValueError(f"Save {heartbeat_file.NAMES[area]}'s Tune on its page first.")
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": f"tune-{area}-{int(time.time())}",
                "text": f"Fieldline's pricing page changed ({check.words}).",
                "done_when": "The user decided whether to answer Fieldline's price cut.",
                "next": "Ask the user whether to answer it.",
                "waiting_on": "atlas",
                "check_at": time.time() + 86400,
            },
            evidence="The round's check of Fieldline's pricing page.",
            task_id="",
            now=time.time(),
        ).id
    name = heartbeat_file.NAMES[area]
    fixture.model.reply(
        ToolCall(
            "StartWakeUp",
            {
                "open_item": item,
                "why": f"Their {name} area's check found Fieldline cut its Pro price.",
                "sources": [],
                "area": area,
            },
        ),
        when=_is_round,
    )
    fixture.model.reply(
        ToolCall("WriteRoundNote", {"note": f"Started {item} for the {name} check."}),
        when=_is_round,
    )
    fixture.model.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": item,
                "heading": "Answer Fieldline's price cut?",
                "questions": [{"question": QUESTION, "options": ["Yes", "No"]}],
            },
        ),
        when=lambda body: not _is_round(body) and item in str(body.get("input")),
    )
    _ASKED.append(True)
    return {"open_item": item, "area": area, "question": QUESTION}


SCENARIOS = {"tune-round": _tune_round}
