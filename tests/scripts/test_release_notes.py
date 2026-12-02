"""A desktop version's notes, written from the pull requests merged since the last one: Claude picks
the lines, judges the kind of a pull request with no kind label and names what the user can't see,
and the script holds the lines to the notes' shape, five of each kind, and counts the rest of the
fixes the user would notice, as T3 Code's script does."""

import re
from pathlib import Path
from typing import Any

import pytest

from scripts import release_notes
from scripts.release_notes import PullRequest, notes_from, pull_request_numbers, word_problems

ROOT = Path(__file__).resolve().parents[2]


def pr(number: int, title: str, labels: tuple[str, ...] = ()) -> PullRequest:
    return PullRequest(number=number, title=title, labels=labels, body="")


PRS = [
    pr(501, "ESO-424: a new version of Atlas says what's new", ("enhancement", "P3")),
    pr(502, "ESO-413: a chat no longer turns bold after a check-back", ("bug", "P3")),
    pr(503, "ESO-414: the rerun tests keep to their fixed date"),
    pr(504, "ESO-420: Home's greeting keeps its words", ("bug", "P5")),
    pr(505, "ESO-421: a lost Slack says so", ("bug", "P4")),
]


def answer(
    new: list[dict[str, Any]] | None = None,
    fixed: list[dict[str, Any]] | None = None,
    kinds: list[dict[str, Any]] | None = None,
    internal: list[int] | None = None,
) -> dict[str, Any]:
    return {
        "new": new or [],
        "fixed": fixed or [],
        "kinds": kinds if kinds is not None else [{"pr": 503, "kind": "bug"}],
        "internal": internal if internal is not None else [503],
    }


def asked(reply: dict[str, Any]) -> tuple[list[str], Any]:
    prompts: list[str] = []

    def ask(prompt: str) -> dict[str, Any]:
        prompts.append(prompt)
        return reply

    return prompts, ask


def test_the_notes_are_the_shape_the_app_reads() -> None:
    prompts, ask = asked(
        answer(
            new=[
                {
                    "name": "What's new",
                    "sentence": "Each new version of Atlas says what changed before it restarts.",
                    "prs": [501],
                }
            ],
            fixed=[{"sentence": "A chat no longer turns bold again on its own.", "prs": [502]}],
        )
    )
    assert notes_from(PRS, ask) == {
        "new": [
            {
                "name": "What's new",
                "sentence": "Each new version of Atlas says what changed before it restarts.",
            }
        ],
        "fixed": ["A chat no longer turns bold again on its own."],
        # 504 and 505: bugs no line covers. 503 is internal.
        "more_fixes": 2,
    }
    (prompt,) = prompts
    assert "#502 ESO-413: a chat no longer turns bold after a check-back [bug, P3]" in prompt
    assert "#503 ESO-414: the rerun tests keep to their fixed date [no kind label]" in prompt


def test_the_script_counts_the_fixes_no_line_covers_from_their_kinds() -> None:
    _, ask = asked(
        answer(fixed=[{"sentence": "A chat no longer turns bold again on its own.", "prs": [502]}])
    )
    # 501 is an enhancement, 502 has its line, 503 is internal: 504 and 505 are left.
    assert notes_from(PRS, ask)["more_fixes"] == 2


def test_a_pull_request_with_no_kind_label_is_counted_by_claudes_judgment() -> None:
    _, judged_a_bug = asked(answer(kinds=[{"pr": 503, "kind": "bug"}], internal=[]))
    _, judged_new = asked(answer(kinds=[{"pr": 503, "kind": "enhancement"}], internal=[]))
    # A label stands over a judgment: 502 stays a bug.
    _, relabelled = asked(answer(kinds=[{"pr": 502, "kind": "enhancement"}], internal=[503]))

    assert notes_from(PRS, judged_a_bug)["more_fixes"] == 4
    assert notes_from(PRS, judged_new)["more_fixes"] == 3
    assert notes_from(PRS, relabelled)["more_fixes"] == 3


def test_a_fix_the_user_cant_see_stays_out_of_the_count() -> None:
    _, ask = asked(answer(internal=[503, 504]))
    assert notes_from(PRS, ask)["more_fixes"] == 2


def test_lines_past_five_are_counted_as_smaller_fixes() -> None:
    _, ask = asked(
        answer(
            new=[{"name": f"New {n}", "sentence": f"Does {n}.", "prs": [501]} for n in range(7)],
            fixed=[{"sentence": f"Fixed {n}.", "prs": [502]} for n in range(6)],
            internal=[503, 504, 505],
        )
    )
    notes = notes_from(PRS, ask)
    assert [line["name"] for line in notes["new"]] == [f"New {n}" for n in range(5)]
    assert len(notes["fixed"]) == 5
    assert notes["more_fixes"] == 2 + 1


def test_nothing_that_qualifies_is_no_lines() -> None:
    _, ask = asked(answer(internal=[502, 503, 504, 505]))
    assert notes_from(PRS, ask) == {"new": [], "fixed": [], "more_fixes": 0}


def test_an_empty_release_asks_nobody() -> None:
    def ask(_: str) -> dict[str, Any]:
        raise AssertionError("Claude was asked about no pull requests")

    assert notes_from([], ask) == {"new": [], "fixed": [], "more_fixes": 0}


def test_a_line_for_no_pull_request_of_this_release_is_left_out() -> None:
    _, ask = asked(
        answer(
            new=[{"name": "Made up", "sentence": "Something nobody merged.", "prs": [999]}],
            fixed=[{"sentence": "Something else nobody merged.", "prs": []}],
            internal=[502, 503, 504, 505],
        )
    )
    assert notes_from(PRS, ask) == {"new": [], "fixed": [], "more_fixes": 0}


@pytest.mark.parametrize(
    "rule",
    [
        "cuts meaningful steps or wait time",
        "at the end of the range",
        "routine fixes",
        "dev-only features",
        "judge its kind from its title and description",
    ],
)
def test_claude_is_given_t3_codes_rules(rule: str) -> None:
    assert rule in release_notes.INSTRUCTIONS


@pytest.mark.parametrize(
    ("subjects", "numbers"),
    [
        (["Merge pull request #548 from esoteria-hq/vivek/eso-414-two"], [548]),
        (["ESO-414: the rerun tests keep to their fixed date (#548)"], [548]),
        (
            ["ESO-402: Atlas 0.1.8", "Merge pull request #546 from x", "Merge pull request #546"],
            [546],
        ),
    ],
)
def test_the_pull_requests_are_read_from_mains_merges(
    subjects: list[str], numbers: list[int]
) -> None:
    assert pull_request_numbers(subjects) == numbers


def test_words_the_app_should_never_say_are_named() -> None:
    long = " ".join(["word"] * 21) + "."
    problems = word_problems(
        {
            "new": [{"name": "A name far too long for the update card's line", "sentence": long}],
            "fixed": ["Atlas tells the rep — at once.", "s" * 161],  # allow-word: rep
            "more_fixes": 0,
        }
    )
    assert any("20 words" in problem for problem in problems)
    assert any("dash" in problem for problem in problems)
    assert any('"rep"' in problem for problem in problems)  # allow-word: rep
    assert any("over 40 characters" in problem for problem in problems)
    assert any("over 160 characters" in problem for problem in problems)


def test_the_limits_are_the_apps() -> None:
    # The app's notes check (desktop/src/shared/release-notes.ts) is the one source: a file the
    # script writes within these is one the app shows.
    source = (ROOT / "desktop" / "src" / "shared" / "release-notes.ts").read_text()

    def app(name: str) -> int:
        found = re.search(rf"export const {name} = (\d+);", source)
        assert found, name
        return int(found.group(1))

    assert app("MOST_LINES") == release_notes.MOST_LINES
    assert app("MOST_NAME_LENGTH") == release_notes.MOST_NAME_LENGTH
    assert app("MOST_SENTENCE_LENGTH") == release_notes.MOST_SENTENCE_LENGTH
    assert app("MOST_WORDS") == release_notes.MOST_WORDS
    assert app("MOST_MORE_FIXES") == release_notes.MOST_MORE_FIXES


def test_a_count_the_app_refuses_is_named() -> None:
    assert word_problems({"new": [], "fixed": [], "more_fixes": 999}) == []
    problems = word_problems({"new": [], "fixed": [], "more_fixes": 1000})
    assert any("over 999 smaller fixes" in problem for problem in problems)
