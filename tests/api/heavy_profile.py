"""A busy user's year with Atlas, recorded the way the engine records it, for the first-read
budgets (`test_first_read_budgets.py`): result cards the user discussed at length, waiting cards,
a year of decided cards and of documents, routines that ran all year, a full Rolodex and long
chats. Every helper writes through one connection in one transaction, so a year seeds in seconds.

The words are a salesperson's, at the lengths Atlas writes them live (a result of a paragraph or
two, a reply of a few, a step's output of a few KB)."""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime, timedelta
from itertools import cycle, islice

from atlas.store import action_reviews, approvals, card_worth, published_files, sessions, tasks
from atlas.store.db import transaction
from atlas.store.requested_actions import Allowed, record
from atlas.store.rolodex_pages import Change, write
from atlas.store.sessions import DisplayMetadata, Message, ToolCall
from atlas.store.worth import Worth

DAY = 86_400.0

_SENTENCES = (
    "Priya at Acme asked whether the pilot can start before the end of the quarter.",
    "Northwind's renewal is up in six weeks and their usage dropped 18% since August.",
    "Sam replied to the pricing email and wants a call with procurement on Thursday.",
    "The Globex champion moved to a new team, so the deal needs a new sponsor.",
    "HubSpot shows the Initech opportunity at Proposal with a close date next Friday.",
    "Dana forwarded the security questionnaire; three answers still need legal's review.",
    "Two contacts at Umbrella opened the case study twice since Monday.",
    "The quote for Hooli is $48,000 a year with a 10% discount for a two-year term.",
)


def prose(length: int, at: int = 0) -> str:
    """About `length` characters of a salesperson's sentences, starting from the `at`th."""
    words: list[str] = []
    for sentence in islice(cycle(_SENTENCES), at % len(_SENTENCES), None):
        if sum(len(w) + 1 for w in words) >= length:
            break
        words.append(sentence)
    return " ".join(words)


def _task(
    database: sessions.sqlite3.Connection,
    session_id: str,
    instruction: str,
    *,
    now: float,
    trigger: str = "event",
    result: str = "",
    parent: tasks.Task | None = None,
) -> tasks.Task:
    message = sessions.add_message(database, session_id, Message("user", instruction), now=now)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction=instruction,
        trigger=trigger,
        toolset="proactive" if trigger == "event" else trigger,
        owner="atlas",
        now=now,
        parent_id=parent.id if parent else None,
    )
    tasks.finish(database, task, "completed", now=now, result=result)
    return task


def _session(
    database: sessions.sqlite3.Connection, source: str, now: float, title: str = ""
) -> str:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source=source, model="gpt", now=now)  # pyright: ignore[reportArgumentType] - the seeds name sources as plain strings
    if title:
        sessions.set_title(database, session_id, title, source="rep")
    return session_id


def _steps(database: sessions.sqlite3.Connection, task: tasks.Task, count: int) -> None:
    """`count` steps the task ran, each with a few KB of output, as a reading's steps have."""
    for number in range(count):
        call = f"{task.id}-{number}"
        arguments = json.dumps({"query": prose(120, number)})
        database.execute(
            "INSERT INTO task_steps(task_id,call_id,name,arguments,status,output) "
            "VALUES(?,?,?,?,'completed',?)",
            (task.id, call, "SearchEmail", arguments, prose(4_000, number)),
        )


def _reply(database: sessions.sqlite3.Connection, session_id: str, number: int, now: float) -> None:
    """One reply of a run that streams its words and steps: three calls (a search, a CRM read and
    a document it wrote), their few KB of output each, and its answer."""
    calls = [
        ToolCall(f"c{number}-0", "SearchEmail", json.dumps({"query": prose(150, number)})),
        ToolCall(f"c{number}-1", "HubSpotRead", json.dumps({"record": "deal", "id": "18273645"})),
        ToolCall(
            f"c{number}-2",
            "WriteDocument",
            json.dumps({"name": "one-pager.md", "content": prose(6_000, number)}),
        ),
    ]
    sessions.add_message(
        database, session_id, Message("assistant", prose(200, number), tool_calls=calls), now=now
    )
    for call in calls:
        sessions.add_message(
            database,
            session_id,
            Message(
                "tool",
                prose(4_000, number),
                tool_call_id=call.call_id,
                tool_name=call.name,
                display_metadata=DisplayMetadata(ok=True, summary="Read 12 emails from Acme."),
            ),
            now=now,
        )
    sessions.add_message(database, session_id, Message("assistant", prose(900, number)), now=now)


def result_card(
    database: sessions.sqlite3.Connection, number: int, *, now: float, questions: int, steps: int
) -> tasks.Task:
    """A result card of Atlas's own work, its `steps` steps, two files it sent, and the user's
    discussion of it, `questions` asked with Atlas's replies and their follow-up tasks: a card the
    user talked about stays on Home (`execution_attention.faded`)."""
    at = now - number * 60
    task = _task(
        database,
        _session(database, "event", at),
        "A change Atlas noticed",
        now=at,
        result=prose(700, number),
    )
    _steps(database, task, steps)
    discussion = _session(database, "job", at)
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,"
        "visible,communication,shown_at,your_move,discussion_session_id) "
        "VALUES(?,NULL,?,?,'event',?,1,?,?,?,?)",
        (
            task.id,
            f"Acme renewal is at risk ({number})",
            at,
            uuid.uuid4().hex,
            prose(700, number),
            at,
            prose(160, number + 1),
            discussion,
        ),
    )
    for asked in range(questions):
        followup = _task(
            database,
            discussion,
            prose(140, asked),
            now=at + asked,
            trigger="job",
            result=prose(900, asked),
        )
        _reply(database, discussion, asked, at + asked)
        database.execute("INSERT INTO execution_followups VALUES(?,?)", (followup.id, task.id))
    for name in ("Acme renewal plan.pdf", "Usage since August.csv"):
        published(database, task, name, at)
    return task


def published(database: sessions.sqlite3.Connection, task: tasks.Task, name: str, at: float) -> str:
    content = (prose(2_000, len(name)) + task.id).encode()
    file = published_files.publish(
        database,
        task_id=task.id,
        session_id=task.session_id,
        name=name,
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=at,
    )
    published_files.mark_sent(database, [file.id], at)
    return file.id


def email(number: int) -> dict[str, object]:
    """An email draft Atlas wrote, as long as a real follow-up."""
    return {
        "to": [f"buyer{number}@acme.com"],
        "cc": ["dana@acme.com"],
        "bcc": [],
        "subject": f"Next steps on the pilot ({number})",
        "body": prose(1_500, number),
        "thread_id": None,
        "attachments": [],
    }


def waiting_email(
    database: sessions.sqlite3.Connection, session_id: str, number: int, *, now: float
) -> approvals.Card:
    return approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id=uuid.uuid4().hex,
        connection_id=None,
        account="dana@northwind.io",
        kind="email.send",
        payload=email(number),
        summary=f"Email buyer{number}@acme.com",
        now=now,
    )


def busy_home(database: sessions.sqlite3.Connection, *, now: float, cards: int = 200) -> None:
    """`cards` result cards the user discussed, every fifth with an email draft waiting in it."""
    with transaction(database):
        for number in range(cards):
            task = result_card(database, number, now=now, questions=5, steps=25)
            if number % 5 == 0:
                draft = waiting_email(database, task.session_id, number, now=now - number * 60)
                action_reviews.bind(database, draft.id, task)


def waiting_cards(database: sessions.sqlite3.Connection, *, now: float, count: int) -> None:
    """`count` email drafts waiting in the user's chats, a few days' worth after time away."""
    with transaction(database):
        for number in range(count):
            chat = _session(database, "chat", now - number * 600, f"Follow up {number}")
            waiting_email(database, chat, number, now=now - number * 600)


PILOT = Worth(
    deal_id="companies/acme.md#Acme pilot",
    amount_cents=4_000_000,
    currency="USD",
    book="grow",
    basis="Acme pilot",
    how="Acme's open deal, $40,000 at Proposal, read from HubSpot deal 18273645 on 3 Oct",
    source="HubSpot deal 18273645",
)


def decided_year(database: sessions.sqlite3.Connection, *, now: float, per_day: int) -> None:
    """A year of cards the user decided, `per_day` a day, every fourth worth the pilot."""
    with transaction(database):
        for day in range(365):
            chat = _session(database, "chat", now - day * DAY, f"Day {day}")
            for number in range(per_day):
                at = now - day * DAY - number * 600
                card = waiting_email(database, chat, day * per_day + number, now=at)
                if number % 4 == 0:
                    card_worth.keep(database, card.id, PILOT, now=at)
                approvals.start_sending(database, card.id, email(number), now=at, by="pressed")
                approvals.finish(database, card.id, "sent", problem=None, result_link=None)


def results_today(database: sessions.sqlite3.Connection, *, now: float, count: int) -> None:
    """`count` emails that went today with no card, under the user's rule: Home's Results."""
    rule = Allowed("rule", "Send my follow-up emails without asking")
    with transaction(database):
        chat = _session(database, "chat", now, "Follow-ups")
        task = _task(database, chat, "Send the follow-ups", now=now, trigger="chat")
        for number in range(count):
            card = waiting_email(database, chat, number, now=now - number * 60)
            record(database, card.id, task.id, rule)
            approvals.start_sending(database, card.id, email(number), now=now - number * 60)
            approvals.finish(database, card.id, "sent", problem=None, result_link=None)


def _brief(
    database: sessions.sqlite3.Connection, kind: str, day: date, at: float, *, reads: int
) -> None:
    task = _task(database, _session(database, "event", at), "Write the brief", now=at)
    for number in range(reads):
        call = f"{task.id}-{number}"
        database.execute(
            "INSERT INTO task_steps(task_id,call_id,name,arguments,status,output) "
            "VALUES(?,?,'SearchEmail','{}','completed',?)",
            (task.id, call, json.dumps([{"subject": prose(80, number)}])),
        )
    identity = uuid.uuid4().hex
    starts = (
        datetime(day.year, day.month, day.day, 15, tzinfo=UTC).isoformat()
        if kind != "morning"
        else None
    )
    database.execute(
        "INSERT INTO briefs(id,kind,occurrence,meeting_id,starts_at,for_date,title,created_at,"
        "task_id,skill_id,skill_version,body) VALUES(?,?,?,NULL,?,?,?,?,?,'s','1',?)",
        (
            identity,
            kind,
            identity,
            starts,
            day.isoformat(),
            f"{kind} {day}",
            at,
            task.id,
            prose(3_000, int(at)),
        ),
    )


def documents_year(database: sessions.sqlite3.Connection, *, now: float) -> None:
    """A year of what Atlas wrote: a morning brief every day, two meetings' pre and post briefs
    each weekday, and three documents a day made in the user's chats."""
    today = datetime.fromtimestamp(now, UTC).date()
    with transaction(database):
        for back in range(365):
            day = today - timedelta(days=back)
            at = now - back * DAY
            _brief(database, "morning", day, at, reads=6)
            if day.weekday() < 5:
                for kind in ("pre", "pre", "post", "post"):
                    _brief(database, kind, day, at, reads=6)
            chat = _session(database, "chat", at, f"Deck for day {back}")
            task = _task(database, chat, "Make me a one-pager", now=at, trigger="chat")
            for name in ("Pilot one-pager.pdf", "Renewal plan.docx", "Pipeline review.md"):
                published(database, task, name, at)


def routines_year(database: sessions.sqlite3.Connection, *, now: float, count: int) -> None:
    """`count` weekly routines that ran all year, each run's report a page of words."""
    with transaction(database):
        for number in range(count):
            routine_id = uuid.uuid4().hex
            database.execute(
                "INSERT INTO routines (id,name,instruction,schedule,timezone,created_at)"
                " VALUES (?,?,?,'0 9 * * 5','UTC',?)",
                (routine_id, f"Friday pipeline {number}", prose(400, number), now - 365 * DAY),
            )
            for week in range(52):
                at = now - week * 7 * DAY - number
                chat = _session(database, "job", at)
                run = _task(database, chat, "Run", now=at, trigger="job", result=prose(2_500, week))
                database.execute(
                    "INSERT INTO routine_runs (routine_id,task_id,scheduled_at,occurrence)"
                    " VALUES (?,?,?,?)",
                    (routine_id, run.id, at, str(at)),
                )


def rolodex(people: int, companies: int) -> None:
    """A Rolodex a year of reading fills: `people` people and `companies` companies, each company
    with an open deal."""
    changes = [
        Change(
            f"people/person-{n}.md",
            f"---\nkind: person\nname: Person {n}\nhandles: [person{n}@acme{n % companies}.com]\n"
            f"company: companies/company-{n % companies}\nupdated: 2026-10-01\n---\n\n"
            f"# Person {n}\n\n{prose(600, n)}\n\nUncertainties: none.\n",
        )
        for n in range(people)
    ] + [
        Change(
            f"companies/company-{n}.md",
            f"---\nkind: company\nname: Company {n}\nupdated: 2026-10-01\ndeals:\n"
            f"  - name: Pilot {n}\n    stage: meeting\n    amount: 40000\n    currency: USD\n"
            f"    people: [people/person-{n}]\n---\n\n# Company {n}\n\n{prose(900, n)}\n\n"
            "Uncertainties: none.\n",
        )
        for n in range(companies)
    ]
    write(changes, by="atlas", why="reading")


def long_chat(database: sessions.sqlite3.Connection, *, now: float, turns: int) -> str:
    """A chat of `turns` of the user's messages, each answered by a run that talks through
    SendToUser after four steps (a search, a CRM read, a document it wrote and its message)."""
    with transaction(database):
        chat = _session(database, "chat", now - turns * 60, "Acme renewal")
        for turn in range(turns):
            at = now - (turns - turn) * 60
            sessions.add_message(database, chat, Message("user", prose(200, turn)), now=at)
            calls = [
                ToolCall(f"t{turn}-0", "SearchEmail", json.dumps({"query": prose(150, turn)})),
                ToolCall(f"t{turn}-1", "HubSpotRead", json.dumps({"id": "18273645"})),
                ToolCall(
                    f"t{turn}-2",
                    "WriteDocument",
                    json.dumps({"name": "plan.md", "content": prose(6_000, turn)}),
                ),
                ToolCall(
                    f"t{turn}-3",
                    "SendToUser",
                    json.dumps({"type": "text", "content": prose(1_200, turn)}),
                ),
            ]
            private = DisplayMetadata(private=True)
            sessions.add_message(
                database,
                chat,
                Message("assistant", "", tool_calls=calls, display_metadata=private),
                now=at,
            )
            for call in calls:
                sessions.add_message(
                    database,
                    chat,
                    Message(
                        "tool",
                        prose(4_000, turn) if call.name != "SendToUser" else "Sent.",
                        tool_call_id=call.call_id,
                        tool_name=call.name,
                        display_metadata=DisplayMetadata(ok=True, summary="Done."),
                    ),
                    now=at,
                )
    return chat


def long_streamed_chat(database: sessions.sqlite3.Connection, *, now: float, turns: int) -> str:
    """A chat from before SendToUser, whose replies stream their words and steps: each reply's
    steps come back with their arguments."""
    with transaction(database):
        chat = _session(database, "chat", now - turns * 60, "Globex expansion")
        for turn in range(turns):
            at = now - (turns - turn) * 60
            sessions.add_message(database, chat, Message("user", prose(200, turn)), now=at)
            _reply(database, chat, turn, at)
    return chat
