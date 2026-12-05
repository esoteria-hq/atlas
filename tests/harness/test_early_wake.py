"""The early-wake guess: which requests likely need the cloud computer, judged from their words,
the chat's earlier steps and a routine's saved needs and recorded runs, with no model call; an
email or calendar question never wakes it, whatever ran before."""

import sqlite3
from typing import Literal

import pytest

from atlas.harness import early_wake
from atlas.memory.store import MemoryStore
from atlas.store import coding_jobs, db, routines, tasks
from atlas.store.coding_jobs import Job
from atlas.store.sessions import Message, Source, ToolCall, add_message, create_session
from atlas.tools.registry import ToolContext

OFFERED = frozenset({"SearchEmailThreads", "ListCalendarEvents", "OpenUrl", "Shell"})


@pytest.mark.parametrize(
    ("words", "reason"),
    [
        ("Open https://acme.com/pricing and read the plans", "a link in the request"),
        ("Check www.acme.com for their pricing", "a link in the request"),
        ("Go to acme.com and find the pricing page", "browsing in the request"),
        ("Visit their website and find the careers page", "browsing in the request"),
        ("Open the link Dana sent", "browsing in the request"),
        ("Browse G2 for reviews of Acme", "browsing in the request"),
        ("Log in to the Salesforce portal and export the report", "a sign-in in the request"),
        ("Sign in to Gong", "a sign-in in the request"),
        ("Download the invoice PDF from the vendor portal", "a download in the request"),
        ("Run the script in work/clean.py", "a command in the request"),
        ("Run `python clean.py` on the leads", "a command in the request"),
        ("Use the terminal to count the rows", "a command in the request"),
        ("Take a screenshot of their homepage", "browsing in the request"),
        ("Scrape the speaker list from the conference site", "browsing in the request"),
    ],
)
def test_requests_that_need_the_cloud_computer_name_why(words: str, reason: str) -> None:
    assert early_wake.from_words(words) == reason


@pytest.mark.parametrize(
    "words",
    [
        "What did Dana from acme.com say in her last email?",
        "Reply to dana@acme.com and thank her for the call",
        "Any meetings tomorrow?",
        "Open my last email from Dana",
        "Go to my calendar and find a free hour on Thursday",
        "Run my morning brief again",
        "Research Acme's funding and recent news",
        "Do I have open items with Acme?",
        "Check my inbox for anything from stripe.com",
        "Did Bob open the link I sent in my email?",
        "Check my calendar invite link for Thursday",
        "Reply to Dana's email with `thanks, see you then`",
        "Look at the meeting invite from www.acme.com",
    ],
)
def test_requests_that_need_only_apps_name_nothing(words: str) -> None:
    assert early_wake.from_words(words) is None


@pytest.mark.parametrize(
    ("words", "reason"),
    [
        ("Open https://acme.com/pricing and email Dana the plans", "a link in the request"),
        (
            "Log in to the vendor portal and download the invoice they emailed",
            "a sign-in in the request",
        ),
        ("Download the attachment from Dana's email", "a download in the request"),
        ("Take a screenshot of their homepage and email it to Dana", "browsing in the request"),
        ("Use the terminal to count the rows in the CSV Dana emailed", "a command in the request"),
    ],
)
def test_an_email_or_calendar_request_that_asks_for_the_cloud_computer_names_why(
    words: str, reason: str
) -> None:
    assert early_wake.from_words(words) == reason


@pytest.fixture
def database() -> sqlite3.Connection:
    return db.connect()


def _task(
    database: sqlite3.Connection, session_id: str, text: str, *, trigger: Source = "chat"
) -> tasks.Task:
    if not database.execute("SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone():
        create_session(database, session_id, source=trigger, model="gpt-6-luna", now=1.0)
    message_id = add_message(database, session_id, Message("user", text), now=1.0)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=text,
        trigger=trigger,
        toolset=trigger if trigger == "chat" else "routine",
        owner="test",
        now=1.0,
    )


def _used(database: sqlite3.Connection, session_id: str, tool: str) -> None:
    call = ToolCall("call-1", tool, "{}")
    add_message(database, session_id, Message("assistant", "", tool_calls=[call]), now=2.0)
    add_message(
        database,
        session_id,
        Message("tool", "{}", tool_call_id="call-1", tool_name=tool),
        now=2.0,
    )


def _routine(database: sqlite3.Connection, instruction: str) -> str:
    return routines.save(
        database,
        routine_id="pricing-watch",
        name="Pricing watch",
        instruction=instruction,
        schedule="0 9 * * *",
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=1.0,
    ).id


def _run_of(database: sqlite3.Connection, routine_id: str, session_id: str) -> tasks.Task:
    task = _task(database, session_id, "Run the routine", trigger="job")
    database.execute(
        "INSERT INTO routine_runs (routine_id,task_id,scheduled_at,occurrence) VALUES (?,?,?,?)",
        (routine_id, task.id, 1.0, session_id),
    )
    return task


@pytest.mark.parametrize(
    ("follow_up", "reason"),
    [
        ("Which plan is cheapest?", "the chat used the cloud computer"),
        ("Now open their careers page", "browsing in the request"),
    ],
)
def test_a_chat_that_used_the_cloud_computer_wakes_it_for_a_follow_up(
    database: sqlite3.Connection, follow_up: str, reason: str
) -> None:
    first = _task(database, "chat", "Open Acme's pricing")
    _used(database, "chat", "OpenUrl")
    tasks.finish(database, first, "completed", now=3.0)

    task = _task(database, "chat", follow_up)

    assert early_wake.reason(database, task, OFFERED) == reason


@pytest.mark.parametrize(
    ("place", "reason"),
    [("mac", None), ("cloud_computer", "the chat used the cloud computer")],
)
def test_a_chat_that_ran_a_coding_job_wakes_the_cloud_computer_only_for_a_job_there(
    database: sqlite3.Connection, place: Literal["mac", "cloud_computer"], reason: str | None
) -> None:
    # A job on a Mac never touched the cloud computer: waking it for the chat's next message
    # spends the user's machine hours on nothing.
    first = _task(database, "chat", "Fix the login loop in our site's repo")
    _used(database, "chat", "CodingAgent")
    job = Job(
        "job-1", first.id, "atlas", place, "acme/site", "Fix the login", "atlas/job-1", 2.0, None
    )
    coding_jobs.started(database, job, give_up_at=10.0)
    tasks.finish(database, first, "completed", now=3.0)

    task = _task(database, "chat", "How is it going?")

    assert early_wake.reason(database, task, OFFERED) == reason


@pytest.mark.parametrize(
    "question",
    [
        "Any meetings tomorrow?",
        "What's on my calendar on Friday?",
        "Reply to Dana that Thursday works",
        "Did Dana answer my email?",
    ],
)
def test_an_email_or_calendar_question_in_a_chat_that_browsed_never_wakes_it(
    database: sqlite3.Connection, question: str
) -> None:
    first = _task(database, "chat", "Open Acme's pricing")
    _used(database, "chat", "OpenUrl")
    tasks.finish(database, first, "completed", now=3.0)

    task = _task(database, "chat", question)

    assert early_wake.reason(database, task, OFFERED) is None


class _Computer:
    """A cloud computer that records each wake a run starts ahead of its steps."""

    def __init__(self) -> None:
        self.woken: list[str] = []

    def wake_soon(self, reason: str, *, session_id: str) -> None:
        self.woken.append(reason)


def _begin(database: sqlite3.Connection, task: tasks.Task) -> list[str]:
    computer = _Computer()
    context = ToolContext(
        task.session_id, MemoryStore(), database, cloud_computer=computer, task=task
    )
    early_wake.begin(database, context, OFFERED)
    return computer.woken


def test_a_run_wakes_it_as_it_takes_in_the_users_words_not_on_each_later_quantum(
    database: sqlite3.Connection,
) -> None:
    task = _task(database, "chat", "Open Acme's pricing page")
    assert _begin(database, task) == ["browsing in the request"]

    _used(database, "chat", "OpenUrl")
    assert _begin(database, task) == []


def test_an_email_question_in_a_chat_that_browsed_wakes_nothing_message_after_message(
    database: sqlite3.Connection,
) -> None:
    first = _task(database, "chat", "Open Acme's pricing")
    _used(database, "chat", "OpenUrl")
    tasks.finish(database, first, "completed", now=3.0)

    for question in ("Check my inbox for anything from stripe.com", "Any meetings tomorrow?"):
        task = _task(database, "chat", question)
        assert _begin(database, task) == []
        _used(database, "chat", "SearchEmailThreads")
        tasks.finish(database, task, "completed", now=4.0)


@pytest.mark.parametrize(
    "tool",
    ["Screenshot", "SavePageAsPdf", "ListDownloads", "CopyToCloudComputer"],
)
def test_every_tool_that_runs_on_the_cloud_computer_counts_as_offering_it(
    database: sqlite3.Connection, tool: str
) -> None:
    task = _task(database, "chat", "Open https://acme.com/pricing")

    assert early_wake.reason(database, task, frozenset({"SearchEmailThreads", tool})) is not None


def test_an_email_chat_names_nothing(database: sqlite3.Connection) -> None:
    first = _task(database, "chat", "Find Dana's last email")
    _used(database, "chat", "SearchEmailThreads")
    tasks.finish(database, first, "completed", now=3.0)

    task = _task(database, "chat", "Reply that Thursday works")

    assert early_wake.reason(database, task, OFFERED) is None


def test_nothing_is_named_when_the_run_is_offered_no_cloud_computer_tool(
    database: sqlite3.Connection,
) -> None:
    task = _task(database, "chat", "Open https://acme.com/pricing")

    assert early_wake.reason(database, task, frozenset({"SearchEmailThreads"})) is None


def test_a_routine_whose_earlier_runs_used_the_cloud_computer_wakes_it(
    database: sqlite3.Connection,
) -> None:
    routine_id = _routine(database, "Tell me when Acme changes its prices")
    _run_of(database, routine_id, "run-1")
    _used(database, "run-1", "ReadPageText")

    task = _run_of(database, routine_id, "run-2")

    reason = early_wake.reason(database, task, OFFERED)
    assert reason == "the routine's earlier runs used the cloud computer"


def test_a_routine_reads_its_saved_instructions_not_its_opening(
    database: sqlite3.Connection,
) -> None:
    routine_id = _routine(database, "Each morning check https://acme.com/pricing")

    task = _run_of(database, routine_id, "run-1")

    assert early_wake.reason(database, task, OFFERED) == "a link in the request"


def test_an_email_routine_whose_earlier_runs_browsed_names_nothing(
    database: sqlite3.Connection,
) -> None:
    routine_id = _routine(database, "Each morning list my unanswered emails")
    _run_of(database, routine_id, "run-1")
    _used(database, "run-1", "ReadPageText")

    task = _run_of(database, routine_id, "run-2")

    assert early_wake.reason(database, task, OFFERED) is None


def test_an_email_routine_names_nothing(database: sqlite3.Connection) -> None:
    routine_id = _routine(database, "Each morning list unanswered emails")

    task = _run_of(database, routine_id, "run-1")

    assert early_wake.reason(database, task, OFFERED) is None


def test_a_wake_up_on_someone_elses_words_reads_no_words(database: sqlite3.Connection) -> None:
    task = _task(
        database, "wake", "New email from Dana: see https://acme.com/pricing", trigger="event"
    )

    assert early_wake.reason(database, task, OFFERED) is None
