"""Seed a disposable profile (ATLAS_HOME) with long chats whose runs are recorded through the
store's own functions, as a chat turn records them: a user message, 5-15 model calls each sent a
~30 KB instructions text, ~12 KB of tools and the chat's history (capped at its last 40 items,
as compaction keeps it) plus the run's own growing items, tool results of 2-6 KB, then the reply.

    ATLAS_HOME=... uv run python .scratch/trace-work-speed/seed.py chats 50 300
    ATLAS_HOME=... uv run python .scratch/trace-work-speed/seed.py backlog 1000 20

Prints a JSON line naming the sessions and how many runs each holds."""

import json
import random
import sys
import time
import uuid
from contextlib import closing
from typing import Any

from atlas.store import runs, traces
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from atlas.store.usage import Usage

MODEL = "gpt-6-luna"
WORDS = (
    "the user works with accounts and their deals meetings follow ups email drafts calendar "
    "notes atlas reads what changed since the last look and says what matters next for each "
    "person company and open item keep the voice short and plain never invent figures ask when "
    "unsure check the rolodex before writing and cite the source of every claim made"
).split()
TOOLS = [
    "SearchMail", "ReadMail", "DraftReply", "SendMail", "ReadCalendar", "CreateEvent",
    "SearchRolodex", "ReadRolodexPage", "WriteRolodexPage", "WebSearch", "WebRead",
    "UpdateMemory", "ReadFile", "WriteFile", "RunCode", "CreateTodo", "AskUserQuestion",
    "SearchCRM", "UpdateDeal", "ReadDoc", "WriteDoc", "Browse", "Schedule", "Notify",
]


def words(rng: random.Random, size: int) -> str:
    out: list[str] = []
    length = 0
    while length < size:
        word = rng.choice(WORDS)
        out.append(word)
        length += len(word) + 1
    return " ".join(out)


def tool_schemas(rng: random.Random) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": name,
            "description": words(rng, 300),
            "parameters": {
                "type": "object",
                "properties": {
                    f"arg{i}": {"type": "string", "description": words(rng, 60)} for i in range(3)
                },
            },
        }
        for name in TOOLS
    ]


def one_run(
    database: Any,
    rng: random.Random,
    session_id: str,
    history: list[dict[str, Any]],
    instructions: str,
    tools: list[dict[str, Any]],
    now: float,
) -> float:
    asked = words(rng, rng.randint(80, 600))
    message_id = add_message(database, session_id, Message(role="user", content=asked), now=now)
    run = runs.begin(
        database,
        session_id=session_id,
        task_id=None,
        trigger="chat",
        toolset="chat",
        surface="chat",
        prompt_version="seed",
        model=MODEL,
        now=now,
        start=runs.Start(message_id=message_id, connected=[], memory={}),
    )
    token = runs.current.set(run)
    own: list[dict[str, Any]] = [
        {"role": "user", "content": [{"type": "input_text", "text": asked}]}
    ]
    used = Usage(input_tokens=0, cached_tokens=0, output_tokens=0, reasoning_tokens=0)
    try:
        for step in range(rng.randint(5, 15)):
            body = {
                "model": MODEL,
                "instructions": instructions,
                "input": history[-40:] + own,
                "tools": tools,
                "reasoning": {"effort": "medium"},
                "max_output_tokens": 16000,
            }
            begun = traces.begin(None, body, model=MODEL, now=now)
            call_id = f"call_{uuid.uuid4().hex[:20]}"
            name = rng.choice(TOOLS)
            arguments = json.dumps({"arg0": words(rng, 120), "arg1": words(rng, 40)})
            call_used = Usage(
                input_tokens=rng.randint(9000, 20000),
                cached_tokens=rng.randint(5000, 9000),
                output_tokens=rng.randint(100, 800),
                reasoning_tokens=rng.randint(0, 300),
            )
            traces.ended(
                begun,
                status="answered",
                output=traces.Output(
                    text=words(rng, 200), tool_calls=[(call_id, name, arguments)]
                ),
                usage=call_used,
                first_token_at=now + 0.4,
                now=now + 1.5,
            )
            if begun is not None:
                database.execute("UPDATE trace_calls SET kind = 'run' WHERE id = ?", (begun.id,))
            result = words(rng, rng.randint(2000, 6000))
            traces.tool_called(
                database,
                call_id=call_id,
                name=name,
                arguments=arguments,
                output=result,
                ok=True,
                summary=f"{name} done",
                started_at=now + 1.5,
                now=now + 2.5,
            )
            own += [
                {"type": "function_call", "call_id": call_id, "name": name, "arguments": arguments},
                {"type": "function_call_output", "call_id": call_id, "output": result},
            ]
            used = Usage(
                input_tokens=used.input_tokens + call_used.input_tokens,
                cached_tokens=used.cached_tokens + call_used.cached_tokens,
                output_tokens=used.output_tokens + call_used.output_tokens,
                reasoning_tokens=used.reasoning_tokens + call_used.reasoning_tokens,
            )
            now += 3 + step * 0.01
    finally:
        runs.current.reset(token)
    reply = words(rng, rng.randint(200, 1500))
    add_message(database, session_id, Message(role="assistant", content=reply), now=now)
    own.append({"role": "assistant", "content": [{"type": "output_text", "text": reply}]})
    history += own
    runs.end(database, run.id, ending="answered", detail=None, usage=used, now=now)
    return now + 30


def chat(database: Any, rng: random.Random, n_runs: int, start: float, title: str) -> str:
    session_id = f"seed-{uuid.uuid4().hex[:12]}"
    create_session(database, session_id, source="chat", model=MODEL, now=start)
    database.execute("UPDATE sessions SET title = ? WHERE id = ?", (title, session_id))
    instructions = words(rng, 30_000)
    tools = tool_schemas(rng)
    history: list[dict[str, Any]] = []
    now = start
    for _ in range(n_runs):
        now = one_run(database, rng, session_id, history, instructions, tools, now)
    return session_id


def main() -> None:
    kind, *sizes = sys.argv[1:]
    rng = random.Random(7)
    began = time.time()
    # Recent, so no copy is past Langfuse's 90 days; one run's minutes apart.
    start = began - 20 * 24 * 3600
    seeded: dict[str, int] = {}
    with closing(connect()) as database:
        if kind == "chats":
            for n in map(int, sizes):
                seeded[chat(database, rng, n, start, f"Long chat of {n} runs")] = n
        else:
            total, per_chat = map(int, sizes)
            for i in range(total // per_chat):
                seeded[chat(database, rng, per_chat, start + i * 3600, f"Backlog chat {i}")] = (
                    per_chat
                )
        calls = database.execute("SELECT count(*) FROM trace_calls").fetchone()[0]
        tools = database.execute("SELECT count(*) FROM trace_tool_calls").fetchone()[0]
        waiting = database.execute("SELECT count(*) FROM trace_outbox").fetchone()[0]
    print(
        json.dumps(
            {
                "sessions": seeded,
                "calls": calls,
                "tool_calls": tools,
                "outbox": waiting,
                "seconds": round(time.time() - began, 1),
            }
        )
    )


if __name__ == "__main__":
    main()
