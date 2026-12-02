"""A routine's run as the scheduler starts it: the routine's four fields once in its instructions
("This routine", saying who set it up), a first message built once when the run starts, the tools
it may use (chat's), and quiet retries that surface when retrying can't help any more."""

import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import run_record, task_authority
from atlas.harness.agent import Agent
from atlas.memory.store import MemoryStore
from atlas.proactive import routine_block, scheduler
from atlas.store import (
    execution_cards,
    frozen_prompts,
    notifications,
    routine_recovery,
    routines,
    runs,
    sessions,
    stuck_cards,
    task_directions,
    tasks,
)
from atlas.store.connections import save_connection
from atlas.store.db import connect, transaction
from atlas.tools.registry import ToolContext, capability_names
from atlas.tools.toolsets import ASK_USER_QUESTION
from tests.fakes.fake_openai import FakeOpenAI
from tests.store.work_origins import NOW, asked, saved_routine, scheduled_from, woken

pytestmark = pytest.mark.anyio


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna",
            effort=Efforts(
                run="high",
                compression_summary="high",
                memory_upkeep="high",
                title="none",
                rolodex="low",
                vision="medium",
            ),
            compress_at_tokens=250_000,
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


def _block(database: sqlite3.Connection, routine: routines.Routine) -> str:
    found = routines.find(database, routine.id)
    assert found is not None
    return routine_block.text(database, found, None)


def _says_rep(text: str) -> bool:
    return re.search(r"\brep\b", text) is not None


def test_a_routine_the_user_saved_shows_its_four_fields_and_no_tools_or_accounts(
    database: sqlite3.Connection,
) -> None:
    routine = saved_routine(database)
    with transaction(database):
        database.execute("UPDATE routines SET ends_at=? WHERE id=?", (NOW + 30 * 86400, routine.id))

    block = _block(database, routine)

    heading, first, *rest = block.split("\n")
    assert heading == "# This routine"
    assert first.startswith("Acme deals. Set up by the user, accepted January 15, 2027.")
    assert "every Monday at 9 am, until Sunday, February 14, 2027" in first
    assert rest == [
        f"What it's for: {routine.instruction}",
        f"Its id, to change or end it with UpdateRoutine: {routine.id}",
    ]
    assert not _says_rep(block)


def test_a_watching_schedule_names_the_pages_it_watches(database: sqlite3.Connection) -> None:
    routine = saved_routine(database)
    watches = [{"kind": "page", "url": "https://acme.com/pricing"}]
    with transaction(database):
        database.execute(
            "UPDATE routines SET trigger_json=? WHERE id=?",
            (json.dumps({"kind": "schedule", "cron": "0 9 * * 1", "watches": watches}), routine.id),
        )

    assert "every Monday at 9 am, watching the page https://acme.com/pricing" in _block(
        database, routine
    )


def test_a_web_watch_names_the_topic_and_what_counts(database: sqlite3.Connection) -> None:
    routine = saved_routine(database)
    watches: list[dict[str, object]] = [
        {
            "kind": "web",
            "query": "Acme Robotics funding round",
            "looking_for": "A new funding round",
            "domains": [],
        }
    ]
    with transaction(database):
        database.execute(
            "UPDATE routines SET trigger_json=? WHERE id=?",
            (json.dumps({"kind": "schedule", "cron": "0 9 * * 1", "watches": watches}), routine.id),
        )

    assert (
        'watching the web for "Acme Robotics funding round" (worth telling: A new funding round)'
        in _block(database, routine)
    )


def test_an_email_routine_names_who_and_what_its_messages_must_be(
    database: sqlite3.Connection,
) -> None:
    routine = saved_routine(database)
    trigger = {
        "kind": "event",
        "source": "mail.changed",
        "connection_id": "gmail-1",
        "sent_by": ["Kofi", "acme.com"],
        "about": "The field visit dates",
    }
    with transaction(database):
        database.execute(
            "UPDATE routines SET schedule=NULL,trigger_json=? WHERE id=?",
            (json.dumps(trigger), routine.id),
        )

    assert (
        "Runs when mail.changed changes, for messages from Kofi or acme.com about "
        '"The field visit dates".'
    ) in _block(database, routine)


def test_a_check_finishing_the_users_request_names_the_request_and_nothing_narrower(
    database: sqlite3.Connection,
) -> None:
    request = asked(database, "Update the CRM when the contract arrives")
    routine = scheduled_from(database, request)

    block = _block(database, routine)

    first = block.split("\n")[1]
    assert first.startswith(
        "Later check. Set up by Atlas, to finish the user's request "
        '"Update the CRM when the contract arrives" from January 15, 2027. Runs '
    )
    assert "permissions" not in block and "limits" not in block
    assert "Why: Finish when the contract arrives" in block
    assert not _says_rep(block)


def test_atlas_own_follow_up_names_the_wake_up_it_follows(database: sqlite3.Connection) -> None:
    wake_up = woken(database, "Acme's deal moved to Negotiation", directed=False)
    routine = scheduled_from(database, wake_up, "Look at the deal again on Friday")

    first = _block(database, routine).split("\n")[1]

    assert first.startswith("Later check. Set up by Atlas, to follow up its own wake-up about ")
    assert "the user's request" not in first


def test_a_run_reads_its_routine_once_in_its_instructions_and_never_as_the_users_words(
    agent: Agent, database: sqlite3.Connection
) -> None:
    request = asked(database, "Update the CRM when the contract arrives")
    routine = scheduled_from(database, request, limits=("Only Acme's deal",))

    admission = scheduler.enqueue(agent, database, routine, NOW, occurrence=f"scheduled:{NOW}")

    task = tasks.find(database, admission.task_id or "")
    assert task is not None
    prompt = frozen_prompts.frozen_system_prompt(database, task.session_id) or ""
    assert prompt.count("# This routine") == 1
    assert routine.instruction in prompt
    assert task_directions.user_directions(database, task, began_with_theirs=False) == []
    authority = task_authority.of(database, task)
    assert authority.inherited_scope is not None
    assert "Only Acme's deal" in json.dumps(authority.inherited_scope)


def test_with_a_cloud_computer_a_run_is_told_its_folder_keeps_its_document_and_to_publish(
    agent: Agent, database: sqlite3.Connection
) -> None:
    from tests.api.cloud_computers import name_cloud_computer

    name_cloud_computer()
    routine = saved_routine(database)

    admission = scheduler.enqueue(agent, database, routine, NOW, occurrence=f"scheduled:{NOW}")

    task = tasks.find(database, admission.task_id or "")
    assert task is not None
    prompt = frozen_prompts.frozen_system_prompt(database, task.session_id) or ""
    assert (
        "Its folder on the cloud computer: ~/routines/Acme deals/. Every run starts there, and "
        "it keeps what earlier runs made. Update this routine's document there in place rather "
        "than making a new one, and publish each run's result under the same name, so every "
        "version is kept and SearchPublishedFiles finds the newest."
    ) in prompt


def test_the_first_message_is_built_once_when_the_run_starts(
    agent: Agent, database: sqlite3.Connection
) -> None:
    routine = saved_routine(database)
    admission = scheduler.enqueue(agent, database, routine, NOW, occurrence=f"scheduled:{NOW}")
    task = tasks.find(database, admission.task_id or "")
    assert task is not None
    # What an earlier run recorded changes while this one waits to start.
    with transaction(database):
        database.execute(
            "UPDATE routine_memory SET previous_result='Acme moved to Negotiation' "
            "WHERE routine_id=?",
            (routine.id,),
        )

    with transaction(database):
        scheduler.first_message(database, task, NOW + 60)
    with transaction(database):
        database.execute(
            "UPDATE routine_memory SET previous_result='Globex went quiet' WHERE routine_id=?",
            (routine.id,),
        )
        scheduler.first_message(database, task, NOW + 600)

    [message] = sessions.active_messages(database, task.session_id)
    sent = message.api_content or ""
    assert sent.startswith("This run of Acme deals started at ")
    assert "because it was due at " in sent
    assert "What earlier runs recorded, as of " in sent
    assert "Acme moved to Negotiation" in sent and "Globex went quiet" not in sent
    assert routine.instruction not in sent
    assert not _says_rep(sent)


def test_a_run_of_an_occurrence_atlas_no_longer_makes_never_says_the_user_asked_for_it(
    agent: Agent, database: sqlite3.Connection
) -> None:
    # The 8pm pass's runs, admitted before it was removed, still carry its occurrences.
    routine = saved_routine(database)
    admission = scheduler.enqueue(agent, database, routine, NOW, occurrence="reconcile:2026-10-18")
    task = tasks.find(database, admission.task_id or "")
    assert task is not None

    with transaction(database):
        scheduler.first_message(database, task, NOW + 60)

    [message] = sessions.active_messages(database, task.session_id)
    sent = message.api_content or ""
    assert sent.startswith("This run of Acme deals started at ")
    assert "Run now" not in sent and "because Atlas started it itself." in sent


def test_the_first_message_says_what_changed_and_when_memory_was_shortened(
    agent: Agent, database: sqlite3.Connection
) -> None:
    routine = saved_routine(database)
    with transaction(database):
        scheduler.enqueue(
            agent,
            database,
            routine,
            NOW,
            occurrence="observation:1",
            change="What changed: mail.changed · dana@acme.com, noticed Friday.",
        )
    task = tasks.current(database, _session_of(database, routine))
    assert task is not None
    with transaction(database):
        database.execute(
            "UPDATE routine_memory SET progress_json=? WHERE routine_id=?",
            (json.dumps({"processed_items": [f"thread-{n}" for n in range(40)]}), routine.id),
        )
        scheduler.first_message(database, task, NOW + 60)

    [message] = sessions.active_messages(database, task.session_id)
    sent = message.api_content or ""
    assert "What changed: mail.changed" in sent
    assert "shortened" in sent and "UpdateRoutineProgress" in sent
    # A run a change started is the routine's run, never a wake-up of Atlas's own.
    prompt = frozen_prompts.frozen_system_prompt(database, task.session_id) or ""
    assert "\n## Routine run\n" in prompt
    assert "# Looking into a change" not in prompt


def _session_of(database: sqlite3.Connection, routine: routines.Routine) -> str:
    row = database.execute(
        "SELECT t.session_id FROM routine_runs r JOIN tasks t ON t.id=r.task_id "
        "WHERE r.routine_id=?",
        (routine.id,),
    ).fetchone()
    return str(row[0])


def _names(database: sqlite3.Connection, session_id: str) -> frozenset[str]:
    return capability_names(
        frozen_prompts.frozen_tools(database, session_id),
        frozen_prompts.frozen_tool_catalog(database, session_id),
    )


def _open_item_check(database: sqlite3.Connection, routine: routines.Routine) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO open_items(id,goal_key,text,done_when,next,waiting_on,check_at,"
            "created_at,updated_at) VALUES('item-1','goal-1','Follow the PO','It is paid',"
            "'Check it','them',1791648000,1,1)"
        )
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) VALUES('item-1',?,1)",
            (routine.id,),
        )


def test_a_saved_routines_run_never_asks_but_an_open_item_check_does_and_both_save_routines(
    agent: Agent, database: sqlite3.Connection
) -> None:
    saved = saved_routine(database)
    run = scheduler.enqueue(agent, database, saved, NOW, occurrence=f"scheduled:{NOW}")
    check_routine = scheduled_from(database, asked(database, "Chase the PO until it's paid"))
    _open_item_check(database, check_routine)
    check = scheduler.enqueue(agent, database, check_routine, NOW, occurrence=f"scheduled:{NOW}")

    saved_run = tasks.find(database, run.task_id or "")
    check_run = tasks.find(database, check.task_id or "")
    assert saved_run is not None and check_run is not None
    saved_tools = _names(database, saved_run.session_id)
    check_tools = _names(database, check_run.session_id)
    assert ASK_USER_QUESTION not in saved_tools and "UpdateRoutine" in saved_tools
    assert {ASK_USER_QUESTION, "UpdateRoutine"} <= check_tools
    assert "This run follows up Open item item-1." not in (
        frozen_prompts.frozen_system_prompt(database, check_run.session_id) or ""
    )


def test_a_routines_run_has_chats_tools_with_nothing_listed(
    agent: Agent, database: sqlite3.Connection
) -> None:
    save_connection(
        database, provider="google", address="dana@acme.com", name="Dana", scopes=(), now=NOW
    )
    routine = saved_routine(database)

    run = scheduler.enqueue(agent, database, routine, NOW, occurrence=f"scheduled:{NOW}")

    task = tasks.find(database, run.task_id or "")
    assert task is not None
    names = _names(database, task.session_id)
    assert {"EditCrmRecord", "SearchEmailThreads", "ReadEmailThread", "ReadRolodexFile"} <= names
    # Sends and calendar changes are offered; each still waits on its card.
    assert {"DraftExternalMessage", "SendEmail", "SendSlackMessage", "EditCalendarEvent"} <= names
    assert {"UpdateRoutine", "UpdateRoutineProgress", "PublishResultCard"} <= names


def _context(database: sqlite3.Connection, task: tasks.Task, at: float) -> ToolContext:
    return ToolContext(
        task.session_id,
        MemoryStore(),
        database,
        task=task,
        clock=lambda: datetime.fromtimestamp(at, UTC),
    )


def _retry(database: sqlite3.Connection, task_id: str, at: float) -> bool:
    """The run's read failed for a passing reason, as the engine's source reads meet it: whether
    it waits, quietly, to try again."""
    claimed = tasks.claim(database, task_id, "engine", now=at)
    assert claimed is not None
    retrying = routine_recovery.defer(database, claimed, "The mail server timed out.", at)
    if retrying:
        tasks.finish(database, claimed, "waiting", now=at, wait_reason="routine-retry")
    return retrying


def _quiet(database: sqlite3.Connection, task_id: str) -> bool:
    card = execution_cards.find(database, task_id)
    notices = database.execute(
        "SELECT count(*) FROM task_notifications WHERE task_id=?", (task_id,)
    ).fetchone()[0]
    return card is not None and not card.visible and notices == 0


async def test_a_retry_stays_quiet_until_retrying_is_used_up(
    agent: Agent, database: sqlite3.Connection
) -> None:
    routine = saved_routine(database)
    task_id = scheduler.enqueue(agent, database, routine, NOW).task_id or ""

    assert _retry(database, task_id, NOW) is True
    assert routine_recovery.retries_used(database, task_id) == 1
    assert _quiet(database, task_id)
    routine_recovery.wake(database, NOW + 10)
    assert _retry(database, task_id, NOW + 10) is True
    assert routine_recovery.retries_used(database, task_id) == routine_recovery.MOST_RETRIES
    assert _quiet(database, task_id)

    routine_recovery.wake(database, NOW + 30)

    assert _retry(database, task_id, NOW + 30) is False


async def test_a_retry_that_would_come_after_the_routines_end_date_is_shown_instead(
    agent: Agent, database: sqlite3.Connection
) -> None:
    routine = saved_routine(database)
    with transaction(database):
        database.execute("UPDATE routines SET ends_at=? WHERE id=?", (NOW + 7, routine.id))
    found = routines.find(database, routine.id)
    assert found is not None
    task_id = scheduler.enqueue(agent, database, found, NOW).task_id or ""

    assert _retry(database, task_id, NOW) is True
    routine_recovery.wake(database, NOW + 6)

    assert _retry(database, task_id, NOW + 6) is False


async def test_a_retry_pending_still_lets_the_run_say_the_user_must_act(
    agent: Agent, database: sqlite3.Connection
) -> None:
    routine = saved_routine(database)
    task_id = scheduler.enqueue(agent, database, routine, NOW).task_id or ""
    assert _retry(database, task_id, NOW) is True
    assert _quiet(database, task_id)

    routine_recovery.wake(database, NOW + 10)
    claimed = tasks.claim(database, task_id, "engine", now=NOW + 10)
    assert claimed is not None
    assert stuck_cards.stuck(
        database, task_id, "Gmail needs reconnecting.", now=NOW + 10, fix="connect"
    )

    card = execution_cards.find(database, task_id)
    assert card is not None and card.visible
    assert notifications.open_need(database, task_id) is not None


async def test_routine_progress_says_how_many_retries_this_run_has_used(
    agent: Agent, database: sqlite3.Connection
) -> None:
    from atlas.tools.routine_progress import progress

    routine = saved_routine(database)
    task_id = scheduler.enqueue(agent, database, routine, NOW).task_id or ""
    _retry(database, task_id, NOW)
    routine_recovery.wake(database, NOW + 10)
    claimed = tasks.claim(database, task_id, "engine", now=NOW + 10)
    assert claimed is not None

    read = json.loads(progress({"action": "read"}, _context(database, claimed, NOW + 10)))

    assert read["retries"] == {"used": 1, "most": routine_recovery.MOST_RETRIES}


def test_a_routines_run_names_its_routine_and_the_occurrence_it_does(
    agent: Agent, database: sqlite3.Connection
) -> None:
    routine = saved_routine(database)
    admission = scheduler.enqueue(agent, database, routine, NOW, occurrence=f"scheduled:{NOW}")
    task = tasks.find(database, admission.task_id or "")
    assert task is not None

    begun = run_record.begun(database, task, model="gpt-6-luna", now=NOW)
    assert begun is not None

    run = runs.find(database, begun.id)
    assert run is not None
    assert (run.routine_id, run.occurrence, run.trigger) == (routine.id, f"scheduled:{NOW}", "job")
    assert (run.surface, run.parent_run_id) == ("routine", None)


def test_a_one_off_due_while_its_last_run_is_unfinished_runs_once_that_run_ends(
    agent: Agent, database: sqlite3.Connection
) -> None:
    due = NOW + 60
    routine = routines.save(
        database,
        routine_id=None,
        name="Call Priya",
        instruction="Remind me to call Priya about the Acme renewal",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=due,
        now=NOW,
        trigger_json=json.dumps({"kind": "once", "at": due, "timezone": "UTC"}),
    )
    earlier = scheduler.enqueue(agent, database, routine, NOW, occurrence="manual:earlier")
    assert earlier.status == "started" and earlier.task_id is not None

    scheduler.tick(agent, database, due)

    kept = routines.find(database, routine.id)
    assert kept is not None and (kept.enabled, kept.next_at) == (True, due)
    assert [t.id for t in routines.unfinished(database, routine.id)] == [earlier.task_id]

    finished = tasks.claim(database, earlier.task_id, agent.owner, now=due + 1)
    assert finished is not None
    tasks.finish(database, finished, "completed", now=due + 30)
    scheduler.tick(agent, database, due + 60)

    [later] = routines.unfinished(database, routine.id)
    assert later.id != earlier.task_id
    ran = routines.find(database, routine.id)
    assert ran is not None and ran.next_at is None
