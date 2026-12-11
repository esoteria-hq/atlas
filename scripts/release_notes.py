# /// script
# requires-python = ">=3.12"
# dependencies = ["anthropic>=1,<2"]
# ///
"""Write what's new in a desktop version, from the pull requests merged since the last `desktop-v*`
tag, for the developer to review and commit as `desktop/release-notes/<version>.json`.

Run it when bumping the desktop version: `uv run --script scripts/release_notes.py 0.1.9`, with an
Anthropic key in `ANTHROPIC_API_KEY` (never in the repo). Claude picks the lines by T3 Code's rules
(`pingdotgg/t3code`, `scripts/generate-release-notes.ts`), adapted to Atlas, judges the kind of
each pull request with no kind label and names the ones the user can't see; this script, as T3's
does, holds the lines to the shape the app reads (`desktop/src/shared/release-notes.ts`: at most
five New and five Fixed lines, and their lengths) and counts the other fixes the user would notice,
with the lines past five, into "Plus N smaller fixes". `desktop/scripts/check-release-notes.ts`
holds a bumped version, and its release, to the file. `--print` writes nothing.
"""

import argparse
import importlib
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "desktop" / "release-notes"
# The app's limits (desktop/src/shared/release-notes.ts), which a test holds these to.
MOST_LINES = 5
MOST_NAME_LENGTH = 40
MOST_SENTENCE_LENGTH = 160
MOST_WORDS = 20
MOST_MORE_FIXES = 999
MODEL = "claude-opus-5-5"
BODY_LIMIT = 600
# A pull request's kind is its label; one without a label is judged from its words (INSTRUCTIONS).
BUG = "bug"
KINDS = (BUG, "enhancement")

MERGED = re.compile(r"^Merge pull request #(\d+)\b|\(#(\d+)\)$")
OLD_WORD = re.compile(r"\b(?:rep's|reps'|reps|rep)\b", re.IGNORECASE)  # allow-word: rep

INSTRUCTIONS = """\
Write the notes the Atlas desktop app shows for its new version, in its What's new panel and on \
the card that offers the update. Atlas is a proactive AI agent for one person, the user: it \
answers in chats, brings cards to Needs you, writes Documents, runs Routines and keeps the \
Rolodex, through the apps on Connectors.

The input is every pull request merged since the last version: its number, its title (it starts \
with its Linear issue's id), its labels and the start of its description. Its kind is its Linear \
issue's, a label: bug or enhancement (P0 to P5 is its severity). About a quarter carry no kind \
label and say "no kind label": for each of those, judge its kind from its title and description, \
and give it in kinds.

Give a change a New line only when it lets the user do something they could not do before, \
removes a real limit they hit in normal use, or cuts meaningful steps or wait time from a common \
task. Judge the outcome, not the label. A new setting, a large diff or one more edge case is not \
enough.

Give a fix a Fixed line only when it fixed lost work, or an everyday task the user could not \
finish. Leave isolated failures, cosmetic polish and routine fixes in the count: the script \
counts every bug no line covers. Name in internal each pull request the user can't see, so the \
count leaves it out: internal work (tests, CI, docs, the developer's scripts and skills, deploys, \
refactors and dependency bumps) and dev-only features (developer mode, verify runs, what only an \
unpackaged build shows). Give those no line. Group pull requests only when they deliver one \
outcome. At most five New and five Fixed lines; stop when the qualifying changes run out, even if \
that leaves none.

A New line has a short name (two to four words, no final period) and one sentence of at most 20 \
words; a Fixed line is one sentence of at most 20 words, saying what works now. Describe the \
behaviour as it shipped at the end of the range: when a later pull request changed a feature, say \
what the last one left. Use the words the app shows (Home, Needs you, chats, cards, Documents, \
Routines, the Rolodex, Connectors, Settings) and write to the user as "you". No issue ids, pull \
request numbers, file, code or model names, hype, exclamation marks or em dashes. Each line lists \
in prs the numbers of the pull requests it covers."""

LINES = {"type": "array", "items": {"type": "integer"}}
SCHEMA = {
    "type": "object",
    "properties": {
        "new": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "sentence": {"type": "string"},
                    "prs": LINES,
                },
                "required": ["name", "sentence", "prs"],
                "additionalProperties": False,
            },
        },
        "fixed": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"sentence": {"type": "string"}, "prs": LINES},
                "required": ["sentence", "prs"],
                "additionalProperties": False,
            },
        },
        "kinds": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "pr": {"type": "integer"},
                    "kind": {"type": "string", "enum": list(KINDS)},
                },
                "required": ["pr", "kind"],
                "additionalProperties": False,
            },
        },
        "internal": LINES,
    },
    "required": ["new", "fixed", "kinds", "internal"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    labels: tuple[str, ...]
    body: str

    @property
    def kind(self) -> str | None:
        """Its Linear issue's kind, from its labels; None when it carries none."""
        return next((label for label in self.labels if label in KINDS), None)


Ask = Callable[[str], dict[str, Any]]


def pull_request_numbers(subjects: Iterable[str]) -> list[int]:
    """The pull requests main's first-parent subjects merged, each once, in order."""
    numbers: list[int] = []
    for subject in subjects:
        found = MERGED.search(subject.strip())
        number = found and int(found.group(1) or found.group(2))
        if number and number not in numbers:
            numbers.append(number)
    return numbers


def notes_from(prs: list[PullRequest], ask: Ask) -> dict[str, Any]:
    """The notes for `prs` from Claude's answer to `ask`: its lines that cover a pull request of
    this release, five of each kind kept, and counted, as T3 Code's script does, every bug the
    user would notice that no line covers (a label's kind, else Claude's judgment), with each line
    past five."""
    if not prs:
        return {"new": [], "fixed": [], "more_fixes": 0}
    answer = ask(_prompt(prs))
    known = {pr.number for pr in prs}

    def ours(line: dict[str, Any]) -> bool:
        return bool(known & set(line["prs"]))

    added = [line for line in answer["new"] if ours(line)]
    fixed = [line for line in answer["fixed"] if ours(line)]
    covered = {number for line in added + fixed for number in line["prs"]}
    judged = {item["pr"]: item["kind"] for item in answer["kinds"]}
    unseen = set(answer["internal"])
    bugs = {
        pr.number
        for pr in prs
        if (pr.kind or judged.get(pr.number)) == BUG
        and pr.number not in covered
        and pr.number not in unseen
    }
    cut = max(0, len(added) - MOST_LINES) + max(0, len(fixed) - MOST_LINES)
    return {
        "new": [
            {"name": line["name"].strip(), "sentence": line["sentence"].strip()}
            for line in added[:MOST_LINES]
        ],
        "fixed": [line["sentence"].strip() for line in fixed[:MOST_LINES]],
        "more_fixes": len(bugs) + cut,
    }


def word_problems(notes: dict[str, Any]) -> list[str]:
    """What the developer should fix by hand before committing the notes."""
    names = [line["name"] for line in notes["new"]]
    sentences = [line["sentence"] for line in notes["new"]] + notes["fixed"]
    problems = [
        f"over {MOST_WORDS} words: {sentence}"
        for sentence in sentences
        if len(sentence.split()) > MOST_WORDS
    ]
    problems += [
        f"over {most} characters, which the app refuses: {words}"
        for words, most in [(name, MOST_NAME_LENGTH) for name in names]
        + [(sentence, MOST_SENTENCE_LENGTH) for sentence in sentences]
        if len(words) > most
    ]
    if notes["more_fixes"] > MOST_MORE_FIXES:
        problems.append(
            f"over {MOST_MORE_FIXES} smaller fixes, which the app refuses: {notes['more_fixes']}"
        )
    for words in sentences + names:
        if "—" in words or "–" in words:
            problems.append(f"a long dash: {words}")
        if OLD_WORD.search(words):
            problems.append(f'"rep" for the user: {words}')  # allow-word: rep
    return problems


def _prompt(prs: list[PullRequest]) -> str:
    lines: list[str] = []
    for pr in prs:
        labels = [*pr.labels, *([] if pr.kind else ["no kind label"])]
        body = " ".join(pr.body.split())[:BODY_LIMIT]
        lines.append(f"#{pr.number} {pr.title} [{', '.join(labels)}]\n{body}".rstrip())
    return "The pull requests merged since the last version:\n\n" + "\n\n".join(lines)


def ask_claude(prompt: str) -> dict[str, Any]:
    """Claude's lines for the prompt, as SCHEMA shapes them."""
    # Only this script needs the SDK: `uv run --script` installs it; the engine's venv has none.
    anthropic: Any = importlib.import_module("anthropic")

    client: Any = anthropic.Anthropic()
    response: Any = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=INSTRUCTIONS,
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": prompt}],
    )
    if response.stop_reason == "refusal":
        sys.exit("Claude declined to write the notes; write them by hand.")
    if response.stop_reason == "max_tokens":
        sys.exit("Claude's answer was cut off; run it again.")
    text: str = next(block.text for block in response.content if block.type == "text")
    return json.loads(text)


def _run(*args: str) -> str:
    return subprocess.run(args, cwd=ROOT, check=True, capture_output=True, text=True).stdout


_STABLE_TAG = re.compile(r"^desktop-v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def last_tag() -> str:
    tags = [
        tag
        for tag in _run("git", "tag", "--list", "desktop-v*", "--sort=-v:refname").split()
        if _STABLE_TAG.fullmatch(tag)
    ]
    if not tags:
        sys.exit("No desktop-v* tag to start from; pass --since.")
    return tags[0]


def merged_between(since: str, until: str) -> list[PullRequest]:
    subjects = _run("git", "log", "--first-parent", "--format=%s", f"{since}..{until}")
    prs: list[PullRequest] = []
    for number in pull_request_numbers(subjects.splitlines()):
        view = json.loads(
            _run("gh", "pr", "view", str(number), "--json", "number,title,labels,body")
        )
        labels = tuple(label["name"] for label in view["labels"])
        prs.append(PullRequest(view["number"], view["title"], labels, view["body"] or ""))
    return prs


def main() -> None:
    parser = argparse.ArgumentParser(description=" ".join((__doc__ or "").split("\n\n")[0].split()))
    parser.add_argument("version", help="the desktop version the notes are for, such as 0.1.9")
    parser.add_argument("--since", help="the tag the release starts after (the latest desktop-v*)")
    parser.add_argument("--until", default="origin/main", help="the release's last commit")
    parser.add_argument("--print", action="store_true", help="print the notes, write nothing")
    options = parser.parse_args()
    since = options.since or last_tag()
    prs = merged_between(since, options.until)
    print(f"{len(prs)} pull requests merged in {since}..{options.until}", file=sys.stderr)
    notes = notes_from(prs, ask_claude)
    text = json.dumps(notes, indent=2, ensure_ascii=False) + "\n"
    for problem in word_problems(notes):
        print(f"fix by hand: {problem}", file=sys.stderr)
    if options.print:
        print(text, end="")
        return
    NOTES.mkdir(exist_ok=True)
    path = NOTES / f"{options.version}.json"
    path.write_text(text)
    print(f"Wrote {path.relative_to(ROOT)}: read it, fix what it says, and commit it.")


if __name__ == "__main__":
    main()
