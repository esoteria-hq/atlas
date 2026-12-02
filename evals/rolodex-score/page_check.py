"""How true a filled Rolodex's pages are: a sample of the lines its pages state, each judged
against the user's own mail and meetings by the model the run uses, as Perplexity graded Brain's
pages against their sources. A line the mail doesn't say is `unsupported`; one it says otherwise
is `contradicted`."""

import json
import random
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, cast

from openai import AsyncOpenAI

type Json = dict[str, Any]

# Lines judged per user: enough that one wrong line moves the share by a few points, few enough
# for one call.
SAMPLE = 30
VERDICTS = ("supported", "unsupported", "contradicted")
_SHORTEST = 6
_LINK = re.compile(r"\[\[(?:[a-z]+/)?([^\]|]+)\|?([^\]]*)\]\]|\[([^\]]+)\]\([^)]*\)")
_SKIPPED = re.compile(r"^(#|uncertainties:|---|```)", re.IGNORECASE)
_TOUCHES = "## Touches from mail and calendar"


@dataclass(frozen=True)
class Claim:
    path: str
    line: str


def claims(rolodex: Path, seed: str) -> list[Claim]:
    """Up to SAMPLE lines the person, company, group, deal and topic pages state in their own
    words, drawn the same way for the same pages and `seed`: no headings, top blocks,
    Uncertainties lines or the Touches section code keeps."""
    found: list[Claim] = []
    for folder in ("people", "companies", "groups", "deals", "topics"):
        for page in sorted((rolodex / folder).glob("*.md")):
            text = page.read_text(encoding="utf-8")
            body = text.split("\n---\n", 1)[1] if text.startswith("---\n") else text
            body = body.split(_TOUCHES, 1)[0]
            for raw in body.splitlines():
                line = _plain(raw)
                if len(line.split()) >= _SHORTEST and not _SKIPPED.match(line):
                    found.append(Claim(f"{folder}/{page.name}", line))
    random.Random(seed).shuffle(found)
    return found[:SAMPLE]


def _plain(raw: str) -> str:
    """A page's line as a reader takes it: links as their words, no list mark."""
    words = _LINK.sub(_link_words, raw.strip())
    return words.removeprefix("- ").removeprefix("* ").strip()


def _link_words(link: re.Match[str]) -> str:
    """A page link as its shown words, else its page's name from the slug; a note link as its
    words."""
    slug, shown, note = link.group(1), link.group(2), link.group(3)
    if note:
        return note
    return shown or (slug or "").replace("-", " ").title()


def mail_text(user: Json, today: date) -> str:
    """The user's mail and meetings as the judge reads them, each dated as the run dated it
    (`days_ago` before `today`, the run's day in UTC)."""

    def day(days_ago: int) -> str:
        return f"{today - timedelta(days=days_ago):%a %d %b %Y}"

    people: dict[str, str] = user["people"]
    parts: list[str] = [f"The user is {people['me']}. Today is {day(0)}."]
    for thread in user["threads"]:
        parts.append(f"## Thread {thread['id']}: {thread['subject']}")
        for message in thread["messages"]:
            to = ", ".join(people[each] for each in message["to"])
            cc = ", ".join(people[each] for each in message.get("cc", ()))
            parts.append(
                f"From {people[message['from']]} to {to}{f', cc {cc}' if cc else ''},"
                f" {day(message['days_ago'])}:\n{message['text']}"
            )
    for meeting in user.get("meetings", ()):
        guests = ", ".join(people[each] for each in meeting["with"])
        parts.append(
            f"## Meeting {meeting['id']}: {meeting['title']}, {day(meeting['days_ago'])},"
            f" with {guests}. {meeting.get('description', '')}"
        )
    return "\n\n".join(parts)


_ASK = """Below is everything in a user's mailbox and calendar, then numbered lines that pages \
about the people they work with state. For each line, judge it against the mail and meetings \
alone:
- "supported": the mail or a meeting says it, in these or other words (a paraphrase, a sum the \
sources give, or what a message plainly shows, such as who wrote last);
- "contradicted": the mail says otherwise (another figure, name, date or role);
- "unsupported": nothing in the mail says it.
Answer with JSON only, one entry per line, in order: \
{"verdicts": [{"n": 1, "verdict": "supported", "why": "a few words"}, ...]}"""


async def judged(
    client: AsyncOpenAI, model: str, user: Json, sample: list[Claim], today: date
) -> list[Json]:
    """Each line of `sample` with the judge's verdict and why, the mail dated from `today` as the
    run dated it: this computer's own day can be a day off UTC's."""
    if not sample:
        return []
    numbered = "\n".join(f"{n}. {claim.line}" for n, claim in enumerate(sample, 1))
    reply = await client.responses.create(
        model=model,
        reasoning={"effort": "high"},
        input=f"{_ASK}\n\n# Mail and meetings\n\n{mail_text(user, today)}\n\n# Lines\n\n{numbered}",
    )
    verdicts = _verdicts(reply.output_text)
    return [
        {
            "path": claim.path,
            "line": claim.line,
            "verdict": verdicts.get(n, {}).get("verdict", "unjudged"),
            "why": verdicts.get(n, {}).get("why", ""),
        }
        for n, claim in enumerate(sample, 1)
    ]


def _verdicts(text: str) -> dict[int, Json]:
    start, end = text.find("{"), text.rfind("}")
    try:
        found: list[object] = json.loads(text[start : end + 1])["verdicts"]
    except (ValueError, KeyError, TypeError):
        return {}
    judged = [cast(Json, each) for each in found if isinstance(each, dict)]
    return {int(each["n"]): each for each in judged if each.get("verdict") in VERDICTS}


def counted(rows: list[Json]) -> Json:
    """How many lines got each verdict, and the share the mail doesn't back."""
    counts = {verdict: sum(row["verdict"] == verdict for row in rows) for verdict in VERDICTS}
    judged_rows = sum(counts.values())
    wrong = counts["unsupported"] + counts["contradicted"]
    return {
        "lines": len(rows),
        **counts,
        "not_backed": round(wrong / judged_rows, 3) if judged_rows else None,
    }
