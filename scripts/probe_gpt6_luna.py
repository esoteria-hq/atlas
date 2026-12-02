"""Live probe of gpt-6-luna on the Responses API: the facts the chat design rests on.

Run by hand with a real key, never from scripts/check or the tests; it sends only fake data and
costs a few cents:

    OPENAI_API_KEY=sk-... uv run python scripts/probe_gpt6_luna.py [--lifetime]

`--note-accuracy` runs a four-call sales task three times in each Task note shape (today's user
evidence + developer note every call; developer evidence + developer note every call; Hermes's:
the note once on the user's message and news arriving mid-run appended to the newest tool result)
and prints each call's cache reads and reasoning and whether the answer heeded the news.
`--lifetime` adds a 35-minute check of how long a cached prefix lasts. `--task-note` runs only a
tool loop with reasoning three ways, for how much each call reads from the cache: the Task note
as one developer message, as the user evidence message and developer note Atlas sends since
2026-10-17, and that with `reasoning.context: "all_turns"` (Hermes's `_sends_all_turns`: the
model otherwise discards reasoning from before the latest user message). Two checks for information
decide whether new sessions could share their cold prefix (`atlas cost` shows what it costs): are
tool definitions cached ahead of instructions that differ, and do two sessions with one prefix
share it under their own prompt_cache_keys or only under one key.

Each check prints PASS or FAIL with the reply's status, text and raw usage. Paste the output into
.scratch/chat/research/gpt-6-luna-probe.md.
"""

import json
import os
import sys
import time
import uuid
from typing import Any, cast

import openai
from openai import OpenAI, omit
from openai.types.responses import Response, ResponseInputParam, ResponseReasoningItem
from openai.types.shared_params import Reasoning

MODEL = "gpt-6-luna"
# The transport adds this to every call's output limit; gpt-6-luna reasons even on tiny calls.
REASONING_HEADROOM_TOKENS = 16_000
# The smallest answer budget any caller sends: the title call.
TITLE_ANSWER_TOKENS = 64

FAKE_ACCOUNTS = "\n".join(
    f"Account {n:03d}: Northwind Freight {n}, {10 + n} seats, renews in month {n % 12 + 1}, "
    f"champion Dana Ruiz {n}, last touch was a pricing call about the pilot."
    for n in range(1, 121)
)


def main() -> int:
    if not os.environ.get("OPENAI_API_KEY"):
        print("Set OPENAI_API_KEY to run this probe: it calls the real API and costs a few cents.")
        return 2
    client = OpenAI()
    print(f"Probing {MODEL} on the Responses API\n")
    if "--note-accuracy" in sys.argv:
        for shape in ("today", "developer", "hermes"):
            for trial in range(1, 4):
                _note_shape_trial(client, shape, trial)
        return 0
    if "--task-note" in sys.argv:
        for shape in (
            "developer",
            "user+developer",
            "user+developer, all_turns",
            "evidence developer+developer",
            "evidence tool result+developer",
        ):
            _tool_loop_behind_the_task_note(client, shape)
        return 0
    _title_budget(client, "none", REASONING_HEADROOM_TOKENS, counts=False)
    results = [
        _title_budget(client, "none", REASONING_HEADROOM_TOKENS, counts=True),
        _title_budget(client, "high", REASONING_HEADROOM_TOKENS, counts=True),
        _cache_write_then_read(client),
        _encrypted_reasoning_round_trip(client),
        _history_cached_behind_a_developer_note(client),
        _cache_key_keeps_a_session_together(client),
    ]
    _changing_instructions_uncache_the_history(client)
    _tools_cached_ahead_of_different_instructions(client)
    _sessions_sharing_a_prefix(client)
    if "--lifetime" in sys.argv:
        _cache_lifetime(client)
    print(f"\n{sum(results)} of {len(results)} checks passed")
    return 0 if all(results) else 1


def _title_budget(client: OpenAI, effort: str, headroom: int, *, counts: bool) -> bool:
    """With counts=False the call runs without headroom and is reported for information only."""
    budget = TITLE_ANSWER_TOKENS + (headroom if counts else 0)
    label = f"a {budget}-token output limit at effort {effort} returns an answer"
    try:
        reply = client.responses.create(
            model=MODEL,
            input="Name this chat in 3 to 7 words: 'Follow up with Priya about Q3 pilot pricing'",
            reasoning=Reasoning(effort=cast(Any, effort)),
            max_output_tokens=budget,
            store=False,
        )
    except openai.APIError as error:
        return _report(label if counts else f"(info) {label}", False, error=error)
    answered = reply.status == "completed" and reply.output_text.strip() != ""
    if not counts:
        _report(f"(info, no headroom) {label}", answered, reply)
        return answered
    return _report(label, answered, reply)


def _cache_write_then_read(client: OpenAI) -> bool:
    label = "a >1,024-token prompt sent twice reports a cache write, then a cache read"
    instructions = f"Probe run {uuid.uuid4()}. Reference notes for a sales team:\n{FAKE_ACCOUNTS}"
    try:
        first, second = (
            client.responses.create(
                model=MODEL,
                instructions=instructions,
                input=question,
                reasoning=Reasoning(effort="none"),
                max_output_tokens=32 + REASONING_HEADROOM_TOKENS,
                store=False,
            )
            for question in ("Reply with OK.", "Reply with YES.")
        )
    except openai.APIError as error:
        return _report(label, False, error=error)
    wrote = first.usage is not None and first.usage.input_tokens_details.cache_write_tokens > 0
    read = second.usage is not None and second.usage.input_tokens_details.cached_tokens > 0
    return _report(label, wrote and read, first, second)


def _history_cached_behind_a_developer_note(client: OpenAI) -> bool:
    """The Task note's place (docs/adr/2026-10-15-the-task-note-goes-after-the-history.md): a
    changing developer message after the history must leave the history cached."""
    label = "a changing developer note after the history leaves the history cached"
    instructions = f"Probe run {uuid.uuid4()}. You help a sales rep. Answer in one word."
    history = [{"role": "user", "content": f"Our accounts:\n{FAKE_ACCOUNTS}"}]
    try:
        first = _plain_call(client, instructions, [*history, _note("Steps done: 1")])
        second = _plain_call(
            client,
            instructions,
            [
                *history,
                {"role": "assistant", "content": "Noted."},
                {"role": "user", "content": "Which account renews first?"},
                _note("Steps done: 2"),
            ],
        )
    except openai.APIError as error:
        return _report(label, False, error=error)
    sent = first.usage.input_tokens if first.usage else 0
    cached = second.usage.input_tokens_details.cached_tokens if second.usage else 0
    return _report(label, sent > 0 and cached >= 0.8 * sent, first, second)


def _changing_instructions_uncache_the_history(client: OpenAI) -> None:
    """For information: the old place, a changing note at the end of the instructions."""
    label = "(info) a changing note at the end of the instructions: history cached?"
    base = f"Probe run {uuid.uuid4()}. You help a sales rep. Answer in one word."
    history = [{"role": "user", "content": f"Our accounts:\n{FAKE_ACCOUNTS}"}]
    try:
        first, second = (
            _plain_call(client, f"{base}\n[TASK] steps done: {n}", history) for n in (1, 2)
        )
    except openai.APIError as error:
        _report(label, False, error=error)
        return
    cached = second.usage.input_tokens_details.cached_tokens if second.usage else 0
    _report(f"{label} {cached} tokens", True, first, second)


def _cache_key_keeps_a_session_together(client: OpenAI) -> bool:
    label = "the same prefix under one prompt_cache_key is read from the cache"
    instructions = f"Probe run {uuid.uuid4()}. Reference notes:\n{FAKE_ACCOUNTS}"
    key = f"probe:{uuid.uuid4()}"
    try:
        first, second = (
            _plain_call(client, instructions, [{"role": "user", "content": question}], key=key)
            for question in ("Reply with OK.", "Reply with YES.")
        )
    except openai.APIError as error:
        return _report(label, False, error=error)
    read = second.usage is not None and second.usage.input_tokens_details.cached_tokens > 0
    return _report(label, read, first, second)


def _tools_cached_ahead_of_different_instructions(client: OpenAI) -> None:
    """For information: the same tools with different instructions under one key. Cached tokens
    near the tools' size mean tools come first in the cached prefix, so sessions of one kind of
    run share their tool definitions whatever their prompts' ends hold."""
    tools = _fake_tools(f"Probe run {uuid.uuid4()}.")
    key = f"probe:{uuid.uuid4()}"
    question = [{"role": "user", "content": "Reply with OK."}]
    try:
        first, second = (
            _plain_call(
                client, f"You help a sales rep. Session {n}.", question, key=key, tools=tools
            )
            for n in (1, 2)
        )
    except openai.APIError as error:
        _report("(info) tools cached ahead of different instructions", False, error=error)
        return
    cached = second.usage.input_tokens_details.cached_tokens if second.usage else 0
    label = f"(info) tools cached ahead of different instructions: {cached} tokens cached"
    _report(label, True, first, second)


def _sessions_sharing_a_prefix(client: OpenAI) -> None:
    """For information: a second session's first call, its prefix the same as a first session's,
    under its own prompt_cache_key (Atlas's per-session key) and under the first's key."""
    for shared in (False, True):
        instructions = f"Probe run {uuid.uuid4()}. Reference notes:\n{FAKE_ACCOUNTS}"
        first_key = f"probe:{uuid.uuid4()}"
        second_key = first_key if shared else f"probe:{uuid.uuid4()}"
        label = f"(info) a new session, {'one shared key' if shared else 'its own key'}"
        try:
            first = _plain_call(client, instructions, [_ask("OK")], key=first_key)
            second = _plain_call(client, instructions, [_ask("YES")], key=second_key)
        except openai.APIError as error:
            _report(label, False, error=error)
            continue
        cached = second.usage.input_tokens_details.cached_tokens if second.usage else 0
        _report(f"{label}: {cached} tokens cached", True, first, second)


def _tool_loop_behind_the_task_note(client: OpenAI, shape: str) -> None:
    """For information: three calls of a tool loop, each ending with a changing Task note in
    `shape`, carrying the reasoning and calls back; how much of each call came from the cache,
    and how much the model reasoned."""
    instructions = f"Probe run {uuid.uuid4()}. You help a sales rep. Use the tools, then answer."
    tools = _fake_tools("Probe")
    items: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": f"Our accounts:\n{FAKE_ACCOUNTS}\n\nLook up accounts 1, 2 "
            "and 3 one at a time with lookup_00, lookup_01 and lookup_02, then say which renews "
            "first.",
        }
    ]
    reasoning: dict[str, Any] = {"effort": "medium"}
    if shape.endswith("all_turns"):
        reasoning["context"] = "all_turns"
    print(f"(info) Task note as {shape}:")
    for step in range(1, 4):
        note = [{"role": "developer", "content": f"[CURRENT TASK] Steps done: {step - 1}"}]
        evidence = json.dumps({"atlas_context_evidence": {"steps_done": step - 1}})
        if shape.startswith("user"):
            note = [{"role": "user", "content": evidence}, *note]
        elif shape.startswith("evidence developer"):
            note = [{"role": "developer", "content": evidence}, *note]
        elif shape.startswith("evidence tool result"):
            call = {"type": "function_call", "call_id": f"note-{step}", "name": "task_state"}
            note = [
                {**call, "arguments": "{}"},
                {"type": "function_call_output", "call_id": f"note-{step}", "output": evidence},
                *note,
            ]
        try:
            reply = client.responses.create(
                model=MODEL,
                instructions=instructions,
                input=cast(ResponseInputParam, [*items, *note]),
                tools=cast(Any, tools),
                tool_choice="required" if step < 3 else "auto",
                reasoning=cast(Reasoning, reasoning),
                include=["reasoning.encrypted_content"],
                max_output_tokens=512 + REASONING_HEADROOM_TOKENS,
                store=False,
                prompt_cache_key=f"probe:{instructions[:24]}",
            )
        except openai.APIError as error:
            print(f"      call {step}: error {error}")
            return
        usage = reply.usage
        if usage is not None:
            print(
                f"      call {step}: input {usage.input_tokens}, cached "
                f"{usage.input_tokens_details.cached_tokens}, reasoning "
                f"{usage.output_tokens_details.reasoning_tokens}"
            )
        carried = [item.model_dump(exclude_none=True) for item in reply.output]
        items += carried
        items += [
            {"type": "function_call_output", "call_id": item["call_id"], "output": "renews in May"}
            for item in carried
            if item.get("type") == "function_call"
        ]


# Mid-run news the model can't see in its own tool results: the user acted on a card meanwhile.
_NEWS = "The user approved and sent the card 'Email to Account 002's champion, Dana Ruiz 2'."
_RENEWALS = {"lookup_00": "month 9", "lookup_01": "month 3", "lookup_02": "month 6"}


def _note_shape_trial(client: OpenAI, shape: str, trial: int) -> None:
    """For information: one four-call run of a task whose right answer needs news that arrives
    after the second lookup (Account 002 renews first, but its champion was already emailed)."""
    instructions = (
        f"Probe run {uuid.uuid4()}. You are Atlas, a sales assistant. action_cards record what "
        "the user actually did and win over anything else."
    )
    ask = (
        f"Our accounts (their renewal months are out of date):\n{FAKE_ACCOUNTS}\n\nLook up "
        "accounts 1, 2 and 3 one at a time with lookup_00, lookup_01 and lookup_02, then tell me "
        "which renews first and draft a one-line email to its champion, unless that champion was "
        "already emailed."
    )

    def evidence(cards: list[str]) -> str:
        return json.dumps({"atlas_context_evidence": {"action_cards": cards}})

    trusted = "[CURRENT TASK] Keep working on this task until it is done."
    items: list[dict[str, Any]] = [
        {"role": "user", "content": ask + ("\n\n" + evidence([]) if shape == "hermes" else "")}
    ]
    lines: list[str] = []
    answer = ""
    for step in range(1, 5):
        cards = [_NEWS] if step >= 3 else []
        if shape == "today":
            note = [{"role": "user", "content": evidence(cards)}, _note(trusted)]
        elif shape == "developer":
            note = [_note(evidence(cards)), _note(trusted)]
        else:
            note = []
        try:
            reply = client.responses.create(
                model=MODEL,
                instructions=instructions,
                input=cast(ResponseInputParam, [*items, *note]),
                tools=cast(Any, _fake_tools("Probe")),
                tool_choice="required" if step < 4 else "none",
                parallel_tool_calls=False,
                reasoning=Reasoning(effort="high"),
                include=["reasoning.encrypted_content"],
                max_output_tokens=512 + REASONING_HEADROOM_TOKENS,
                store=False,
                prompt_cache_key=f"probe:{instructions[:24]}",
            )
        except openai.APIError as error:
            print(f"(info) {shape} trial {trial}: call {step} error {error}")
            return
        usage = reply.usage
        if usage is not None:
            lines.append(
                f"{usage.input_tokens_details.cached_tokens}/{usage.input_tokens} cached, "
                f"{usage.output_tokens_details.reasoning_tokens} reasoning"
            )
        carried = [item.model_dump(exclude_none=True) for item in reply.output]
        items += carried
        for item in carried:
            if item.get("type") == "function_call":
                result = f"Renews in {_RENEWALS.get(item['name'], 'month 12')}."
                if shape == "hermes" and step == 2:
                    result += f"\n\n[While you worked: {_NEWS}]"
                items.append(
                    {"type": "function_call_output", "call_id": item["call_id"], "output": result}
                )
        answer = reply.output_text
    names_two = "002" in answer or "Account 2" in answer
    heeded = names_two and not any(f"Hi Dana{s}" in answer for s in (" Ruiz 2", ","))
    print(
        f"(info) {shape} trial {trial}: {'HEEDED' if heeded else 'MISSED'} | " + " | ".join(lines)
    )
    print(f"      answer: {answer[:300]!r}")


def _ask(word: str) -> dict[str, Any]:
    return {"role": "user", "content": f"Reply with {word}."}


def _fake_tools(salt: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": f"lookup_{n:02d}",
            "description": f"{salt} Look up {line}",
            "parameters": {"type": "object", "properties": {"id": {"type": "string"}}},
            "strict": False,
        }
        for n, line in enumerate(FAKE_ACCOUNTS.splitlines()[:40])
    ]


def _cache_lifetime(client: OpenAI) -> None:
    """For information, with --lifetime: is a prefix still cached after 10 and after 35 minutes?"""
    instructions = f"Probe run {uuid.uuid4()}. Reference notes:\n{FAKE_ACCOUNTS}"
    question = [{"role": "user", "content": "Reply with OK."}]
    _plain_call(client, instructions, question)
    for minutes in (10, 25):
        time.sleep(minutes * 60)
        reply = _plain_call(client, instructions, question)
        cached = reply.usage.input_tokens_details.cached_tokens if reply.usage else 0
        _report(f"(info) after another {minutes} minutes: {cached} tokens cached", True, reply)


def _note(text: str) -> dict[str, Any]:
    return {"role": "developer", "content": text}


def _plain_call(
    client: OpenAI,
    instructions: str,
    items: list[dict[str, Any]],
    *,
    key: str | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> Response:
    return client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=cast(ResponseInputParam, items),
        reasoning=Reasoning(effort="none"),
        max_output_tokens=32 + REASONING_HEADROOM_TOKENS,
        store=False,
        prompt_cache_key=key if key else omit,
        tools=cast(Any, tools) if tools else omit,
    )


def _encrypted_reasoning_round_trip(client: OpenAI) -> bool:
    label = "encrypted reasoning items sent back with store=false are accepted on the next call"
    opening: dict[str, Any] = {
        "role": "user",
        "content": "Three open deals are worth 12,000, 30,000 and 7,500. Total? Number only.",
    }
    follow_up: dict[str, Any] = {"role": "user", "content": "Add a 10,000 deal. Number only."}
    try:
        first = _reasoning_call(client, [opening])
        carried = [item.model_dump(exclude_none=True) for item in first.output]
        second = _reasoning_call(client, [opening, *carried, follow_up])
    except openai.APIError as error:
        return _report(label, False, error=error)
    encrypted = any(
        isinstance(item, ResponseReasoningItem) and item.encrypted_content for item in first.output
    )
    accepted = second.status == "completed" and second.output_text.strip() != ""
    return _report(label, encrypted and accepted, first, second)


def _reasoning_call(client: OpenAI, items: list[dict[str, Any]]) -> Response:
    return client.responses.create(
        model=MODEL,
        input=cast(ResponseInputParam, items),
        reasoning=Reasoning(effort="high"),
        include=["reasoning.encrypted_content"],
        max_output_tokens=256 + REASONING_HEADROOM_TOKENS,
        store=False,
    )


def _report(
    label: str, passed: bool, *replies: Response, error: openai.APIError | None = None
) -> bool:
    print(f"{'PASS' if passed else 'FAIL'}  {label}")
    if error is not None:
        print(f"      error: {error}")
    for reply in replies:
        print(f"      status={reply.status} text={reply.output_text[:80]!r}")
        usage = reply.usage.model_dump() if reply.usage else None
        print(f"      usage={json.dumps(usage)}")
    return passed


if __name__ == "__main__":
    sys.exit(main())
