"""Score one question's chat: was the answer right, did Atlas open the evidence the answer rests on,
did it read the page about the subject, and what it took. Then sum them, overall and by kind of
question."""

import json
import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

type Json = dict[str, Any]

# The calls that open a piece of evidence: an email thread, or a Rolodex source note (raw/…),
# which names the thread it was taken from.
READ_THREAD = "ReadEmailThread"
READ_ROLODEX = "ReadRolodexFile"
ROLODEX_CALLS = {
    "ReadRolodexIndex",
    "SearchRolodex",
    "ReadRolodexFile",
    "ListRolodexLinks",
    "FindRolodexRoutes",
    "ListRolodexHistory",
}
# The calls that show a past chat's messages: one read by its session_id, or a search's matches.
PAST_CHAT_CALLS = {"SearchPastChats", "ReadTranscript"}
# What a chat calls that isn't a lookup: telling the user, and its Status line.
NOT_LOOKUPS = {"SendToUser", "SetStatus"}
_DIGIT_COMMA = re.compile(r"(?<=\d),(?=\d{3}\b)")
_SPACES = re.compile(r"\s+")


def normal(text: str) -> str:
    """Lowercase, with numbers' thousands commas and doubled spaces taken out: "$48,000" reads as
    "$48000", so a fact's spelling needs one alternative, not one per way to write a number."""
    return _SPACES.sub(" ", _DIGIT_COMMA.sub("", text.lower()))


@dataclass(frozen=True)
class Asked:
    """One question's chat: what Atlas told the user, the steps it took (each with its name,
    arguments, status and output), how long it took and what it used."""

    messages: list[str]
    steps: list[Json]
    seconds: float
    usage: Json

    @property
    def answer(self) -> str:
        return "\n\n".join(self.messages)

    def calls(self, name: str) -> list[Json]:
        return [step for step in self.steps if step["name"] == name]


def facts_missing(question: Json, answer: str) -> list[list[str]]:
    """The facts the answer leaves out: each is a list of ways to say it, any one enough."""
    said = normal(answer)
    return [ways for ways in question["must"] if not any(normal(way) in said for way in ways)]


def stale_said(question: Json, answer: str) -> list[str]:
    """The out-of-date values the answer gives, which a right answer never does."""
    said = normal(answer)
    return [way for way in question.get("must_not", []) if normal(way) in said]


def chats_opened(asked: Asked) -> set[str]:
    """The sessions of the past chats the chat read: one it asked for by its session_id, or a
    search's top result, which comes with the messages around its match. A search's other results
    carry one matching message each and browsing lists chats with none, so neither opens one."""
    opened: set[str] = set()
    for step in asked.steps:
        if step["name"] not in PAST_CHAT_CALLS:
            continue
        session = step["arguments"].get("session_id")
        if isinstance(session, str) and session.strip():
            opened.add(session.strip())
            continue
        try:
            found: Json = json.loads(step.get("output") or "")
        except ValueError:
            continue
        if found.get("mode") == "discover" and found["results"]:
            opened.add(str(found["results"][0]["session_id"]))
    return opened


def evidence_opened(question: Json, asked: Asked, chats: Mapping[str, str]) -> list[str]:
    """The question's evidence the chat opened: a thread read whole, or through a Rolodex source
    note that names it; a past chat (`chats` holds each one's session) read, or a search's top
    result."""
    threads = {str(step["arguments"].get("thread_id", "")) for step in asked.calls(READ_THREAD)}
    notes = " ".join(
        str(step.get("output") or "")
        for step in asked.calls(READ_ROLODEX)
        if str(step["arguments"].get("path", "")).startswith("raw/")
    )
    sessions = chats_opened(asked)
    return [
        each
        for each in question["evidence"]
        if each in threads or each in notes or chats.get(each) in sessions
    ]


def page_read(asked: Asked, pages: list[str], about: list[str]) -> bool:
    """Whether the chat read a page about the question's subject: by its path, or by one of the
    subject's addresses (ReadRolodexFile opens the page holding one)."""
    wanted = {page.removesuffix(".md") for page in pages} | {each.lower() for each in about}
    read = {
        str(step["arguments"].get("path", "")).strip().lower().removesuffix(".md")
        for step in asked.calls(READ_ROLODEX)
    }
    return bool(wanted & read)


def verdict(question: Json, asked: Asked, pages: list[str], chats: Mapping[str, str]) -> Json:
    """A question's score. `passed` is the answer being right: every fact named and no
    stale value given. `chats` holds the session of each of the user's past chats."""
    answer = asked.answer
    missing = facts_missing(question, answer)
    stale = stale_said(question, answer)
    opened = evidence_opened(question, asked, chats)
    tools = [step["name"] for step in asked.steps]
    return {
        "id": question["id"],
        "kind": question["kind"],
        "ask": question["ask"],
        "passed": bool(answer.strip()) and not missing and not stale,
        "missing": missing,
        "stale": stale,
        "evidence_recall": round(len(opened) / len(question["evidence"]), 3),
        "reached_evidence": bool(opened),
        "evidence_opened": opened,
        "subject_pages": pages,
        "page_read": page_read(asked, pages, question["about"]),
        "used_rolodex": any(tool in ROLODEX_CALLS for tool in tools),
        "tool_calls": len([tool for tool in tools if tool not in NOT_LOOKUPS]),
        "tools": tools,
        "seconds": asked.seconds,
        **asked.usage,
        "answer": answer,
    }


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 3) if values else 0.0


def _sums(results: list[Json]) -> Json:
    return {
        "questions": len(results),
        "correct": _mean([float(each["passed"]) for each in results]),
        "evidence_recall": _mean([each["evidence_recall"] for each in results]),
        "reached_evidence": _mean([float(each["reached_evidence"]) for each in results]),
        "page_read": _mean([float(each["page_read"]) for each in results]),
        "tool_calls": _mean([each["tool_calls"] for each in results]),
        "seconds": _mean([each["seconds"] for each in results]),
        "input_tokens": _mean([each["input_tokens"] for each in results]),
        "cost_usd": round(sum(each["cost_usd"] for each in results), 4),
        "changed_rolodex": _mean([float(each.get("changed_rolodex", False)) for each in results]),
    }


def summary(results: list[Json]) -> Json:
    """The sums over every question, and by kind of question."""
    kinds: dict[str, list[Json]] = defaultdict(list)
    for each in results:
        kinds[each["kind"]].append(each)
    return {"all": _sums(results), "by_kind": {k: _sums(v) for k, v in sorted(kinds.items())}}


def summary_lines(sums: Json) -> str:
    """The sums as the run prints them."""
    every = sums["all"]
    lines = [
        f"correct {every['correct']:.0%}, evidence recall {every['evidence_recall']:.0%},"
        f" page read {every['page_read']:.0%}, {every['tool_calls']} lookups,"
        f" {every['seconds']}s, {every['input_tokens']:.0f} tokens in,"
        f" ${every['cost_usd']} over {every['questions']} chats;"
        f" {every['changed_rolodex']:.0%} of chats changed the Rolodex"
    ]
    for kind, part in sums["by_kind"].items():
        lines.append(f"  {kind}: correct {part['correct']:.0%} of {part['questions']}")
    return "\n".join(lines)
