"""Bounded interpretation of a routine sentence the user typed, without scheduling work: its name,
its description for the user, its instruction (changed from the saved one when the user edits a
routine), when it runs (a schedule with the public pages or web topic it watches, a one-off time
or an app event), its end date and the apps its runs must reach (`needs`, which code checks
against the connections: `atlas.api.routine_needs`). The reader writes the draft by the
writing-routines skill, whose text its caller pastes after its instructions (`instructions`), as
Atlas reads it before saving a routine in chat. It is given the tools a routine's run can use
(`tool_catalog`) only to judge what the work needs; a routine names no tools."""

import json
from datetime import UTC, datetime
from typing import cast

from atlas.config import rep_timezone
from atlas.harness.openai_transport import ModelError, ModelRequest, OutputSchema
from atlas.harness.side_calls import Asking, ask
from atlas.store import connections
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.sessions import JsonObject, Message
from atlas.store.users_name import users_name
from atlas.tools.registry import ROLODEX_READS, definitions

# What Atlas keeps itself, which a routine reads with no connection.
BUILT_IN_SOURCES: list[JsonObject] = [
    {
        "name": "Rolodex",
        "reads": "the user's people and companies, a page each: their deals, who owes what and"
        " every touch between them",
        "tools": list(ROLODEX_READS),
        "needs": "no connection",
    }
]

INSTRUCTIONS = """You read a sentence the user typed to set up a routine (work Atlas does on a \
schedule or when something changes) and turn it into a draft the user reviews before saving. You \
only read; nothing runs.

Input: sentence; name (the user's name, or null); editing (null, or the saved routine the user \
is changing: its name, instruction and description, the sentence being how it should now be); \
timezone and now (the user's zone and local time); connections (the user's \
connected accounts: id, provider, address, name, state); built_in_sources (sources Atlas keeps \
itself, such as the Rolodex, which need no connection); tools (the tools a routine can \
use, one line each).

A routine is four things: a name, an instruction, when it runs, and an optional end date.

Return JSON only:
- name (short) and description: what the routine does for the user, in one or two plain \
sentences written to them ("you", "your"), without when it runs. It is all the app shows of the \
routine.
- task: the instruction, without the timing: the user's exact outcome and any limits they gave \
(draft only, recipients, accounts, deadlines), what is worth telling them, and what happens when \
nothing is new. Name the accounts and sources it reads in words when the sentence names them. \
Write it as the user's own request in plain words: name them by name, never "the user" (with no \
name, plain directions that name no one), and no tool or action names or ids. When editing, \
start from the saved instruction and change only what the sentence changes; keep the rest.
- schedule: a five-field cron string, or null. schedule_said: the timing in plain words, or null. \
at: a one-off's local date and time (YYYY-MM-DDTHH:MM), or null. Read times in the supplied \
timezone.
- timezone: an IANA zone only when the sentence names another place's time ("9am New York \
time"); otherwise null, and the routine follows the user's own zone wherever they are.
- event: for work that starts when something changes, {source, connection_id, resource, \
event_kinds, sent_by, about}: the app (mail.changed, slack.thread, linear.issue, google.calendar, \
google.drive (in Google Drive, Atlas may see only the files it made), graph.mail, graph.calendar, \
graph.drive, graph.teams, or custom.webhook for a webhook the user sets up), the id from \
connections it comes through (null for custom.webhook), the exact item when the sentence names \
one (a thread, channel, calendar, file or folder), else null, and the kinds of change ([] for \
any). For email (mail.changed, graph.mail) and Slack \
(slack.thread) only: sent_by, the people, addresses or domains the sentence says the message is \
from ("from Kofi", "from anyone at acme.com"; [] when it names none), and about, the topic it \
says the message is about, in one sentence of its words ("replies about the field visit dates"; \
null when it names none). Otherwise null.
- watch_pages: for an explicit watch of public web pages ("tell me when this page changes"), the \
public HTTPS pages enough to check, read each run and compared with the last; otherwise []. Only \
with a schedule. Don't turn a report into a watch, and don't promise cheap checks for broad \
research no single page covers.
- watch_web: for news or developments about a company, person, competitor, market or topic \
anywhere on the web ("tell me when Acme raises money", "let me know if a competitor launches \
X"), {query, looking_for, domains}: what to search the web for, what counts as worth telling the \
user in one sentence, and the bare site names to look on only when the sentence names them \
([] otherwise); otherwise null. One known page changing is watch_pages, not this. Only with a \
schedule. Don't turn a one-off report into a watch.
- ends_at: the local date and time the routine stops (YYYY-MM-DDTHH:MM) when the sentence gives \
one ("this week", "until Friday"), else null.
- needs: every app whose records the routine's runs must read or change, by its id from the \
enum: an app the sentence asks for the user's own data in ("my deals in HubSpot", "our \
Salesforce pipeline", "my Gmail inbox"; Gmail, Google Calendar and Google Drive are google; \
Outlook, Teams and OneDrive are microsoft), or email or calendar for mail or a calendar in no app \
the sentence names. Naming a company is not asking for the user's data in its app: news, \
launches, pricing or anything else public about HubSpot, Salesforce or any company whose app \
Atlas can connect comes from the public web with no connection needed; don't ask which was \
meant. [] when it reaches none (the web, the Rolodex). Code checks each is connected.
- problem: null, or the one thing the user must decide before this can be saved, asked in plain \
words: a missing time for timed work, an unclear source, unclear watch criteria, or which account \
to use when more than one fits (name the accounts by their names or addresses, never by id). Ask \
for decisions, never for internal ids. Never guess a time, source, account or resource.

Timing without a clock:
- Work that starts on a change: schedule=null, at=null, schedule_said="On a source change".
- A custom webhook: event source custom.webhook, no clock, schedule_said="On a verified \
webhook". It is saved switched off until the user sets up and verifies its signed delivery.

What the routine may do when it runs: what the user could ask for in chat. Reads and private \
preparation run. Reversible edits the user asked for to their own records, documents, issues and \
files run directly where routines support them. Sending to people, publishing or sharing, \
campaign sends, payments and other protected actions are prepared as cards for the user's click \
each time. Keep "draft only" and other limits exactly, and never add authority the sentence \
doesn't give.

Every routine remembers its earlier results and progress on its own; that needn't go in task."""


def instructions(skill: str) -> str:
    """The reader's instructions, then the writing-routines skill's text when given."""
    if not skill:
        return INSTRUCTIONS
    return (
        f"{INSTRUCTIONS}\n\nWrite the draft by Atlas's writing-routines skill, below. Here you "
        "only fill the draft's fields; the UpdateRoutine tool it names is how Atlas saves a "
        f"routine in chat, and the user's Save does it here.\n\n{skill}"
    )


# What a routine can start on (the contract's RoutineEventSource).
_EVENT_SOURCES = [
    "linear.issue",
    "slack.thread",
    "mail.changed",
    "google.calendar",
    "google.drive",
    "graph.mail",
    "graph.calendar",
    "graph.drive",
    "graph.teams",
    "custom.webhook",
]
# What a routine may need besides an app by its id: mail or a calendar in any app.
ANY_APP_OF = {"email": ("google", "microsoft"), "calendar": ("google", "microsoft")}
_WORDS: JsonObject = {"type": "string"}
_MAYBE_WORDS: JsonObject = {"type": ["string", "null"]}
_LIST: JsonObject = {"type": "array", "items": _WORDS}


def _strict(**properties: JsonObject) -> JsonObject:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


# The reading the routine.read contract builds a draft routine from, held by strict structured
# output: a field left out or put at the wrong level would fail the whole reading.
FORMAT = OutputSchema(
    "routine_reading",
    _strict(
        name=_WORDS,
        description=_WORDS,
        task=_WORDS,
        schedule=_MAYBE_WORDS,
        schedule_said=_MAYBE_WORDS,
        at=_MAYBE_WORDS,
        timezone=_MAYBE_WORDS,
        event={
            "anyOf": [
                _strict(
                    source={"type": "string", "enum": _EVENT_SOURCES},
                    connection_id=_MAYBE_WORDS,
                    resource=_MAYBE_WORDS,
                    event_kinds=_LIST,
                    sent_by=_LIST,
                    about=_MAYBE_WORDS,
                ),
                {"type": "null"},
            ]
        },
        watch_pages=_LIST,
        watch_web={
            "anyOf": [
                _strict(query=_WORDS, looking_for=_WORDS, domains=_LIST),
                {"type": "null"},
            ]
        },
        ends_at=_MAYBE_WORDS,
        problem=_MAYBE_WORDS,
        needs={
            "type": "array",
            "items": {"type": "string", "enum": [*ANY_APP_OF, *PROVIDER_NAMES]},
        },
    ),
)

# The most of one tool's line the reader is given: its name and its description's first sentence.
_TOOL_LINE_CHARS = 200


def tool_catalog() -> list[str]:
    """The tools a saved routine's run can use, one line each: the name, then its description's
    first sentence."""
    return [_tool_line(tool["name"], str(tool["description"])) for tool in definitions("routine")]


def _tool_line(name: str, description: str) -> str:
    first = " ".join(description.split()).split(". ", 1)[0].rstrip(".")
    line = f"{name}: {first}"
    return line if len(line) <= _TOOL_LINE_CHARS else line[: _TOOL_LINE_CHARS - 1] + "…"


async def read(
    asking: Asking, sentence: str, skill: str = "", *, editing: JsonObject | None = None
) -> JsonObject:
    database = asking.database
    zone = rep_timezone()
    local_now = datetime.fromtimestamp(asking.now, zone or UTC)
    content = json.dumps(
        {
            "sentence": sentence,
            "name": users_name(database),
            "editing": editing,
            "timezone": zone.key if zone else "UTC",
            "now": f"{local_now:%A %Y-%m-%dT%H:%M}",
            "connections": [
                {
                    "id": c.id,
                    "provider": c.provider,
                    "address": c.address,
                    "name": c.name,
                    "state": c.state,
                }
                for c in connections.list_connections(database)
            ],
            "built_in_sources": BUILT_IN_SOURCES,
            "tools": tool_catalog(),
        }
    )
    response = await ask(
        asking,
        ModelRequest(
            instructions(skill),
            [Message("user", content)],
            asking.effort,
            1200,
            output=FORMAT,
            cache_scope="routine_reading",
        ),
        "routine_reading",
    )
    try:
        parsed: object = json.loads(response.text)
        if isinstance(parsed, dict):
            return cast(JsonObject, parsed)
    except ValueError:
        pass
    raise ModelError("Atlas could not read that routine. Try again with its time and timezone.")
