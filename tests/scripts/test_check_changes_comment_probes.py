"""check_changes reads one sentence the same way in a Python comment, a docstring, a desktop
comment and a desktop test's title: what names a dead reference fails in all four, an excuse or
history in all but the title, and an innocent sentence in none."""

from pathlib import Path

import pytest
from check_changes import problems

from tests.scripts.test_check_changes import repo_on_main, write
from tests.scripts.test_check_changes_comments import FIX, on_github, said

ADR = "docs/adr/2026-10-09-atlas-owns-chat-history.md"
ISSUE = "https://github.com/acme/atlas/issues/77"

INNOCENT = [
    "Claude 3.5 Sonnet returns each tool call in its own block.",
    "DeepSeek R1 streams its reasoning before the answer.",
    "GPT-4o rejects an empty system message.",
    "Windows 11 puts the tray icon in the overflow menu.",
    "A 429 from the provider carries Retry-After in seconds.",
    "HTTP 503 (Service Unavailable) means try again shortly.",
    "Step 3 of the sign-in waits for the emailed code.",
    "Tailwind's h-4 and p-2 keep the icon on the text's line.",
    "Profiles from before v0.1.10 are migrated at start.",
    "Q4 revenue is the sum of October, November and December.",
    "The S3 bucket holds exports for a week.",
    "Paper sizes (e.g. A1 paper) come from the printer's list.",
    "The bars follow the layout in the brief (see figure 2).",
    f"The chat history is Atlas's own, as {ADR} decides.",
    f"A workaround, kept per {ADR}.",
    f"A workaround for the paging bug, tracked in {ISSUE}.",
    "Microsoft's legacy auth refuses app passwords.",
    "Not supported yet by Safari, so the fallback draws it.",
    "Older Electron versions crash on this flag.",
    "The vendor's interim results arrive before the final transcript.",
    "Hacker News titles are cut at 80 characters.",
    "Downloads land in a temporary folder that is removed on quit.",
    "A 503 means the service is temporarily down; retry with backoff.",
    "Parses a line like 'todo: call Sam' into a task.",
    "Cells (A1, B2) are written as the user typed them.",
    "Reload (F5) reloads the page, as in a browser.",
    "The default page size (A4) comes from the locale.",
    "H1: the page's one heading; H2 opens a section.",
    "Object storage (R2) holds the uploads.",
    "The reasoning model (R1) streams its thoughts first.",
    "Stripe returns legacy card ids for old customers.",
    "Outlook offers a legacy IMAP login for old accounts.",
    "Days count from D-1 (yesterday) back to D-7.",
    "Fixed upstream in pydantic (PR #9812), which we're on.",
    "The engine doesn't send a count when the list is empty.",
    "Uses the Hack font when the user picks a monospace face.",
    "The user used the old link, so it opens the new one.",
    "Gemini 2.5 Pro (gemini-2.5-pro) takes images inline.",
    "The meeting starts at T-5 minutes with a reminder.",
    "Sizes (S, M, L) map to the chip's padding.",
    "Escape (U+001B) closes the sheet.",
]
DEAD = [
    "ESO-12: the card waits for the reply.",
    "Matches what eso 12 asked for.",
    "The pill stays lit (R24).",
    "One light per page (A-R4).",
    "R194: hover shows the date.",
    "Why it holds is in ." + "scratch/x.md.",
    "Per the spec section 4.2, the card holds.",
    "Spec section 4.2 says the pill lights first.",
    "Per spec R12, the pill lights first.",
    "Lights the pill (see R24, R25).",
    "As decided in REVIEW-FINAL, one light per page.",
    "See the work-areas spec for why.",
    "Until ESO-88 lands, the list is static.",
]
EXCUSES = [
    "Added for the hotfix.",
    "This used to call fetch_all before the rework.",
    "TODO until we ship the new store.",
    "A temporary hack.",
    "TODO: remove once the store migrates.",
    "Reviewer asked for this.",
    "Kept as two calls (PR #140).",
    "Backwards compatibility with the old desktop.",
    "Kept for the old desktop, which still sends the v1 shape.",
    "This was rewritten in the Work redesign; the old path is gone.",
    "Quick fix: the card flickered.",
    "Stopgap until the engine serves the count.",
    "FIXME the scroll jumps.",
    "Removed in PR #140 since nobody used it.",
    "Originally this read the file twice; now once.",
    "As the reviewer suggested, the check runs twice.",
    "Hack: Electron drops focus on the second show.",
    "Remove after the migration ships.",
    "Keep until every user is past 0.1.10.",
    "Legacy path for the old store.",
    "Previously, this read the whole file.",
    "The engine doesn't send the count yet, so the pill guesses.",
    "Changed in the Work redesign to read once.",
    "Moved here in PR #140.",
    "Needed until the next release; drop after.",
    f"A workaround, see {ADR.replace('history', 'histry')}.",
    "A workaround for https://github.com/electron/electron/issues/12345.",
]
# What a docstring may say of the code's own behaviour.
SOFT = [
    "Temporarily disabled until the provider fixes its sandbox.",
    "Keep the window on top for now.",
    "For now the list is static.",
]
FORMS = ("comment", "docstring", "desktop", "title")


def placed(form: str, index: int, sentence: str) -> tuple[str, str]:
    quoted = sentence.replace('"', '\\"')
    return {
        "comment": (f"atlas/probe/c{index}.py", f"x = 1\n# {sentence}\ny = 2\n"),
        "docstring": (f"atlas/probe/d{index}.py", f'def f():\n    """{sentence}"""\n'),
        "desktop": (f"desktop/src/renderer/probe/t{index}.ts", f"const x = 1;\n// {sentence}\n"),
        "title": (
            f"desktop/tests/renderer/probe{index}.test.tsx",
            f'import {{ it }} from "vitest";\nit("{quoted}", () => {{}});\n',
        ),
    }[form]


def fails(form: str, kind: str) -> bool:
    if kind == "dead":
        return True
    if kind == "excuse":
        return form != "title"
    return kind == "soft" and form in ("comment", "desktop")


CASES = [
    *[(sentence, "innocent") for sentence in INNOCENT],
    *[(sentence, "dead") for sentence in DEAD],
    *[(sentence, "excuse") for sentence in EXCUSES],
    *[(sentence, "soft") for sentence in SOFT],
]


@pytest.fixture(scope="module")
def failing(tmp_path_factory: pytest.TempPathFactory) -> set[str]:
    """Every case written in every form into one repo, and the files the check fails."""
    root = repo_on_main(tmp_path_factory.mktemp("probes"), {ADR: "# The chat history\n"})
    on_github(root)
    for index, (sentence, _) in enumerate(CASES):
        for form in FORMS:
            write(root, *placed(form, index, sentence))
    return {problem.split(":")[0] for problem in problems(root) or []}


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize(
    ("index", "sentence", "kind"), [(i, *case) for i, case in enumerate(CASES)]
)
def test_a_sentence_fails_in_the_forms_its_kind_fails_in(
    failing: set[str], index: int, sentence: str, kind: str, form: str
) -> None:
    assert (placed(form, index, sentence)[0] in failing) == fails(form, kind), sentence


def test_an_allow_marker_lets_through_only_a_hits_whole_word(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        "x = 1  # A hack around the flicker.  allow-word: a\n"
        "y = 2  # TODO: drop this.  allow-word: o\n"
        "z = 3  # Stripe's API returns legacy card ids.  allow-word: legacy\n"
        "w = 4  # A workaround, for now.  allow-word: now\n",
    )
    assert said(problems(tmp_path)) == ["hack", "TODO", "workaround"]


def test_a_docstring_is_named_as_one(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(tmp_path, "atlas/a.py", 'def f():\n    """A workaround for the flicker."""\n')
    assert problems(tmp_path) == [
        f'atlas/a.py:2: a docstring says "workaround" and names no record: {FIX}'
    ]


def test_a_pull_requests_bare_number_asks_for_its_link(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "x = 1\n# Kept as two calls (PR #140).\n"
        "y = 2\n# Kept as two calls (https://github.com/acme/atlas/pull/140).\n",
    )
    assert problems(tmp_path) == [
        'atlas/a.py:2: a comment says "(PR #140" and names no record: a pull request\'s bare '
        "number is no record: link it (https://github.com/acme/atlas/pull/140), or say what the "
        "code does now"
    ]


def test_with_no_github_remote_a_bare_number_is_history(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "atlas/a.py", "x = 1\n# Moved here in PR #140.\n")
    assert problems(tmp_path) == [
        'atlas/a.py:2: a comment says "Moved here in PR #140" and names no record: a pull '
        "request's bare number is no record: history lives in git: say what the code does now"
    ]
