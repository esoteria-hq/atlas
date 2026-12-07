"""check_changes fails an added comment, docstring or desktop test title that names a Linear issue
or a spec's code, and a comment or docstring that excuses a stopgap or tells history without
naming the record that says why it stays."""

import re
from pathlib import Path

from check_changes import problems

from tests.scripts.test_check_changes import git, repo_on_main, where, write


def on_github(root: Path, url: str = "https://github.com/acme/atlas.git") -> None:
    """Record `url` as the repo's GitHub remote, as a clone of it does."""
    git(root, "remote", "add", "origin", url)


RECORDS = (
    "an ADR or spec in docs/adr/ or docs/specs/, or a link to an issue or pull request of "
    "acme/atlas"
)
SPEC_CODE = "a spec's code the repo holds no file for"
FIX = f"fix the cause, or name the record that says why it stays in the same comment ({RECORDS})"


def test_an_added_comment_excusing_a_stopgap_without_its_record_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "desktop/src/main/capsule.ts",
        "    // TODO(engine ask 5): a new press goes to the display under the pointer until the "
        "helper can\n"
        "    // say which display the front window is on.\n",
    )
    write(
        tmp_path,
        "desktop/src/preload/bridge.ts",
        "  /** The keys chosen on this computer (`src/shared/keys.ts`); a Mac's only, for now. "
        "*/\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/app/approvals/editing-hold.ts",
        "      } catch {\n"
        "        // Unreachable for now: said again soon, so a reconnect holds it again.\n"
        "      }\n",
    )
    write(
        tmp_path,
        "atlas/a.py",
        "x = f()  # FIXME\n"
        "# The hack below reads pydantic's private field,\n"
        "# which it renames in 3.0.\n"
        "y = g()\n"
        '"""\n'
        "/** A workaround: Electron drops the second focus event,\n"
        " * so the view asks twice. */\n"
        '"""\n'
        "# Temporarily off while the provider's sandbox is down.\n"
        "# A temporary fix until the store has the column.\n"
        "# Skip the second key for now and come back to it.\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/a.ts",
        "/** Holds the card open.\n * A workaround: Electron drops the second focus event. */\n",
    )
    found = problems(tmp_path) or []
    assert (
        f'desktop/src/main/capsule.ts:1: a comment says "TODO" and names no record: {FIX}' in found
    )
    assert f"desktop/src/main/capsule.ts:1: {dead('engine ask 5', SPEC_CODE)}" in found
    found = [problem for problem in found if "a comment says" in problem]
    assert [problem.split(": a comment says ")[1].split(" and")[0] for problem in found] == [
        '"FIXME"',
        '"hack"',
        '"Temporarily"',
        '"temporary"',
        '"for now"',
        '"TODO"',
        '"for now"',
        '"workaround"',
        '"for now"',
    ]
    assert where(found) == [
        ["atlas/a.py", "1"],
        ["atlas/a.py", "2"],
        ["atlas/a.py", "9"],
        ["atlas/a.py", "10"],
        ["atlas/a.py", "11"],
        ["desktop/src/main/capsule.ts", "1"],
        ["desktop/src/preload/bridge.ts", "1"],
        ["desktop/src/renderer/a.ts", "2"],
        ["desktop/src/renderer/app/approvals/editing-hold.ts", "2"],
    ]


def test_a_stopgap_comment_naming_its_record_and_innocent_words_pass(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path,
        {
            "pyproject.toml": '[tool.ruff]\nextend-exclude = [".claude", "skills/atlassian-*"]\n',
            "atlas/old.py": "# A hack, already on main.\n",
            "docs/adr/2026-11-06-capsule-at-pointer.md": "# The front window's display\n",
            "docs/adr/2026-11-07-hacker-news-starts-on.md": "# Hacker News starts on\n",
        },
    )
    on_github(tmp_path, "git@github.com:acme/atlas.git")
    write(tmp_path, "atlas/old.py", "# A hack, already on main.\nx = 1\n")
    write(
        tmp_path,
        "desktop/src/main/capsule.ts",
        "// TODO: the display under the pointer until the helper can say which\n"
        "// display the front window is on (docs/adr/2026-11-06-capsule-at-pointer.md).\n"
        "const at = point();\n"
        "// A workaround for Electron's lost focus (https://github.com/acme/atlas/issues/41).\n"
        "const view = open();\n"
        "/* Off for now: docs/adr/2026-11-07-hacker-news-starts-on.md. */\n",
    )
    write(
        tmp_path,
        "atlas/b.py",
        "# Hacker News needs no account, so it starts on.\n"
        'URL = f"https://hacker-news.firebaseio.com/v0/item/{identifier}.json"\n'
        "# Its temporary files live in the job's own folder, not the sandbox's /tmp.\n"
        "# A step's page budget (3 s here, 25 s on the machine) bounds the work around the "
        "script;\n"
        'SEARCHES_SPENT = "Not run: Atlas had searched the web enough for now."\n'
        "for now in range(100, 1000, 60):\n"
        "    pass\n"
        "def skip(reason: str) -> None:\n"
        '    """The slot is passed by for `reason` for now; kept once, its reason the latest."""\n'
        'SCAFFOLD = """\n'
        "// TODO: replace with a real health-check call to your service\n"
        '"""\n'
        "# the todo list the user keeps\n"
        "# Deepgram sends interim results, then the final transcript.\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/b.tsx",
        "// macOS clears its temporary folders now and then, this one included.\n"
        "/** A card waits until the chat opens or Atlas works in it: a card its run asks for now "
        "lands\n"
        " * in the reply on screen. */\n"
        "// permissions (four that hold Open Atlas, then calls and files for now or later), then\n"
        "const line = `Dictate is on ${chord} for now: tap it to start, and again to stop.`;\n"
        'const said = "Atlas\'s lookups are paused for now: its data allowance is used up.";\n'
        "const url = 'https://example.com/a'; // the job's own temporary and cache folders\n"
        "<p>For now, nothing to show.</p>\n",
    )
    write(tmp_path, ".claude/skills/a/seed.py", "# TODO: kept as captured\n")
    write(tmp_path, "skills/atlassian-forge/scripts/a.py", "# TODO: kept as captured\n")
    assert problems(tmp_path) == []


def test_a_record_a_stopgap_names_is_in_the_repo_or_is_this_repos_issue_or_pull_request(
    tmp_path: Path,
) -> None:
    repo_on_main(
        tmp_path,
        {"docs/adr/2026-11-01-real.md": "# Real\n", "docs/specs/2026-11-01-real.md": "# Real\n"},
    )
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "a = 1  # A hack: docs/adr/made-up.md.\n"
        "b = 2  # A hack: docs/adr/2026-01-01-nothing.md\n"
        "c = 3  # A hack: https://x.y/issues/1\n"
        "d = 4  # A hack: https://github.com/electron/electron/issues/41000\n"
        "e = 5  # A hack: docs/adr/2026-11-01-real.md.\n"
        "f = 6  # A hack (docs/adr/2026-11-01-real.md).\n"
        "g = 7  # A hack: https://github.com/acme/atlas/issues/12\n"
        "h = 8  # A hack (https://github.com/Acme/Atlas/pull/7).\n"
        "i = 9  # A hack: docs/specs/2026-11-01-real.md\n"
        "j = 10  # A hack (ESO-412).\n",
    )
    found = problems(tmp_path) or []
    assert [problem for problem in found if "a comment says" in problem] == [
        f'atlas/a.py:1: a comment says "hack" and names docs/adr/made-up.md, which isn\'t in the '
        f"repo: {FIX}",
        f'atlas/a.py:2: a comment says "hack" and names docs/adr/2026-01-01-nothing.md, which '
        f"isn't in the repo: {FIX}",
        f'atlas/a.py:3: a comment says "hack" and names https://x.y/issues/1, which isn\'t an '
        f"issue or pull request of acme/atlas: {FIX}",
        f'atlas/a.py:4: a comment says "hack" and names '
        f"https://github.com/electron/electron/issues/41000, which isn't an issue or pull request "
        f"of acme/atlas: {FIX}",
        f'atlas/a.py:10: a comment says "hack" and names no record: {FIX}',
    ]


def test_with_no_github_remote_only_an_adr_or_spec_says_why_a_stopgap_stays(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "atlas/a.py", "x = 1  # A hack: https://github.com/acme/atlas/issues/12\n")
    assert problems(tmp_path) == [
        'atlas/a.py:1: a comment says "hack" and names https://github.com/acme/atlas/issues/12, '
        "which can't be checked (this checkout records no GitHub remote): fix the cause, or name "
        "the record that says why it stays in the same comment (an ADR or spec in docs/adr/ or "
        "docs/specs/)"
    ]


def test_for_now_opening_a_comment_or_a_sentence_is_an_excuse(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        "# For now we skip the second key.\n"
        "x = 1\n"
        "# The cache is cold. For now the first read waits.\n"
        "y = 2  # for now we read it twice\n"
        "# A card its run asks for now lands in the reply.\n",
    )
    write(
        tmp_path,
        "desktop/src/a.ts",
        "// For now we skip the second key.\nconst x = 1;\n"
        "/**\n * For now the view asks twice.\n */\n",
    )
    assert where(problems(tmp_path)) == [
        ["atlas/a.py", "1"],
        ["atlas/a.py", "3"],
        ["atlas/a.py", "4"],
        ["desktop/src/a.ts", "1"],
        ["desktop/src/a.ts", "4"],
    ]


def test_stopgap_band_aid_kludge_and_the_other_excuses_fail(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    excuses = (
        "# A stopgap until the provider ships webhooks.",
        "# A band-aid over the provider's empty page.",
        "# Kludge: the page renders twice.",
        "# XXX the second key is ignored.",
        "# A quick fix so the card shows.",
        "# A temp fix while the store lacks the column.",
        "# Read it twice for the time being.",
        "# todo: read the second key.",
    )
    write(tmp_path, "atlas/a.py", "".join(f"{excuse}\nx = 1\n" for excuse in excuses))
    write(
        tmp_path,
        "desktop/src/renderer/app/make/served.ts",
        '// that answers method-not-found is taken as "absent" (the interim path runs, no error is '
        "shown)\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/app/work/next-moves.ts",
        "// in the generated contract yet, so the interim reads below are the only ones (S24).\n",
    )
    found = [problem for problem in problems(tmp_path) or [] if ": a comment says " in problem]
    assert [problem.split(": a comment says ")[1].split(" and")[0] for problem in found] == [
        '"stopgap"',
        '"band-aid"',
        '"Kludge"',
        '"XXX"',
        '"quick fix"',
        '"temp fix"',
        '"for the time being"',
        '"todo:"',
        '"interim"',
        '"interim"',
    ]


def test_a_trailing_comment_stands_alone_so_its_record_covers_no_other_line(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {"docs/adr/a.md": "# A\n"})
    write(
        tmp_path,
        "atlas/a.py",
        "x = 1  # see docs/adr/a.md\ny = 2  # hack\n# A hack, see below.\nz = 3  # docs/adr/a.md\n",
    )
    write(tmp_path, "desktop/src/a.ts", "const x = 1; // see docs/adr/a.md\nconst y = 2; // hack\n")
    assert where(problems(tmp_path)) == [
        ["atlas/a.py", "2"],
        ["atlas/a.py", "3"],
        ["desktop/src/a.ts", "2"],
    ]


def test_a_scripts_strings_are_not_read_as_comments(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "desktop/src/a.ts", "const u = 'a://b'; const t = \"for now.\";\n")
    assert problems(tmp_path) == []


DELETE = "delete the reference and keep what the sentence still says true"


def dead(reference: str, why: str, said_in: str = "a comment") -> str:
    return f"{said_in} names {reference}, {why}: {DELETE}"


HISTORY = (
    "history lives in git: say what the code does now, or name the record that says why it stays "
    f"in the same comment ({RECORDS})"
)


def said(found: list[str] | None) -> list[str]:
    """What each problem quotes a comment, docstring or test title saying."""
    return [said.group(1) for problem in found or [] if (said := _SAYS.search(problem))]


_SAYS = re.compile(r'a (?:comment|docstring|test title) says "([^"]*)"')


def test_an_added_comment_telling_history_or_a_stall_without_its_record_fails(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "x = 1\n"
        '# Its words are the user\'s, never "Subagent" (live 2026-11-03).\n'
        "# The chat blamed a filled-password refusal on loopback addresses (run\n"
        "# 2026-11-18-08-45-35-29198).\n"
        "# A step stored before its tool was renamed has the words the tool it calls now has.\n"
        "# A card made before 2026-11-04 carries the mail service's clock.\n"
        "# Older desktop apps still read and save the business address from Settings.\n"
        "# The four from before are rows an older release left.\n"
        "# As the release before kept an expiry: when, with no wait.\n"
        "# A legacy browser's hold, which has no task.\n"
        "# Its documented Create-Sequence, never checked live.\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/a.ts",
        "const a = 1;\n"
        "/** Retired in brand v5; kept so callers need not change. */\n"
        "/** Today's reads: none, until the engine serves them. */\n"
        "/** A Mac's clock read in render, until ESO-308 moves it to useNow. */\n"
        "/** The engine does not send\n * them yet, so a find is drawn in ink. */\n"
        "// The engine's field is not in the\n// contract yet; main reads it from its own copy.\n"
        "// Pages the engine doesn't serve yet read the sample sources.\n"
        "/** Hiding what was showing plays the capsule's exit (old Atlas's furl and fold). */\n",
    )
    found = problems(tmp_path) or []
    assert said(found) == [
        "live 2026-11",
        "2026-11-18-08-45-35",
        "stored before",
        "made before",
        "Older desktop",
        "older release",
        "the release before",
        "legacy",
        "never checked live",
        "kept so callers",
        "until the engine serves",
        "engine does not send\n  * them yet",
        "not in the\n contract yet",
        "engine doesn't serve yet",
        "old Atlas",
    ]
    assert found[0] == f'atlas/a.py:2: a comment says "live 2026-11" and names no record: {HISTORY}'


def test_history_words_in_another_sense_and_a_port_note_on_the_first_lines_pass(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {"docs/adr/2026-10-01-renames.md": "# Renames\n"})
    on_github(tmp_path)
    write(
        tmp_path,
        "desktop/src/renderer/a.ts",
        "// The user's meetings (old Atlas apps/desktop/src/renderer/lib/today-meetings.ts).\n"
        "const a = 1;\n"
        "/** The new file is written before anything moves, so a failed write leaves it be. */\n"
        "/** The chat it started; null until the engine opens it. */\n"
        "/** Keeps one Glance on disk until the engine confirms it. */\n"
        "// The new chat's id is held: the engine has not answered yet.\n"
        "/** How many pauses an engine not answering yet is waited for. */\n"
        "/** The capsule window as a verify run drives it. */\n"
        "// The static AppImage runtime: the legacy one needs libfuse2.\n"
        "// Computer use, deep research and OpenAI's legacy completions take no tools.\n"
        "/** A build this old must update, so no computer runs an old Atlas for long. */\n"
        "// A run id (`2026-11-08-06-06-54-11338`, as `$V up` prints it) counts as proof.\n"
        "// A step stored before its tool was renamed (docs/adr/2026-10-01-renames.md).\n",
    )
    write(
        tmp_path,
        "atlas/a.py",
        '"""What the file owns."""\n'
        "# How long, in seconds, a connection's actions are kept before they are read again.\n"
        "# The release before reads the check routine's goal.\n"
        "x = 1\n"
        "# Woken by one pause's end, a second may have begun before this ran.\n",
    )
    write(tmp_path, "atlas/b.py", "#!/usr/bin/env python3\n# Ported from old Atlas's brief.py.\n")
    assert problems(tmp_path) == []


def test_old_atlas_past_the_first_lines_is_history(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        '"""What the file owns."""\n# Ported from old Atlas\'s brief.py.\nx = 1\n',
    )
    write(tmp_path, "desktop/src/a.ts", "const a = 1;\n// As old Atlas drew it.\n")
    assert where(problems(tmp_path)) == [["atlas/a.py", "2"], ["desktop/src/a.ts", "2"]]


def test_a_suppressions_reason_telling_history_or_a_stall_fails_like_any_comment(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {"docs/adr/2026-11-01-the-clock.md": "# The clock\n"})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/api/vault_handlers.py",
        "from datetime import datetime  # noqa: TID251 - written before the clock rule\n"
        "from time import time  # noqa: TID251 - read at start, before the clock is set\n"
        "from time import sleep  # noqa: TID251 - kept until docs/adr/2026-11-01-the-clock.md\n",
    )
    write(
        tmp_path,
        "desktop/src/renderer/app/home/HomeToday.tsx",
        "// eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves "
        "it to useNow\n"
        "const now = Date.now();\n"
        "// eslint-disable-next-line react/purity -- a clock read in render, its own minute\n"
        "const then = Date.now();\n",
    )
    assert problems(tmp_path) == [
        'atlas/api/vault_handlers.py:1: a comment says "written before" and names no record: '
        f"{HISTORY}",
        f"desktop/src/renderer/app/home/HomeToday.tsx:1: {dead('ESO-308', 'a Linear issue')}",
    ]


def test_a_docstring_naming_a_dead_reference_or_telling_history_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        '"""A Google file lost, named in the tool result (ESO-402).\n'
        '"""\n'
        "\n"
        "\n"
        "def take() -> None:\n"
        '    """A card made before its tool was renamed reads with the tool\'s name now."""\n'
        "\n"
        "\n"
        "class Reach:\n"
        '    """Waits out a provider still busy.\n'
        "\n"
        "    Gmail counts its quota per minute (old Atlas ADR-890; live 2026-11-03).\n"
        '    """\n',
    )
    found = problems(tmp_path) or []
    assert where(found) == [
        ["atlas/a.py", "1"],
        ["atlas/a.py", "6"],
        ["atlas/a.py", "12"],
        ["atlas/a.py", "12"],
    ]
    assert f"atlas/a.py:1: {dead('ESO-402', 'a Linear issue', 'a docstring')}" in found
    assert f"atlas/a.py:12: {dead('ADR-890', SPEC_CODE, 'a docstring')}" in found
    assert said(found) == ["made before", "old Atlas"]
    assert 'atlas/a.py:6: a docstring says "made before" and names no record' in found[1]


def test_a_docstrings_port_note_and_stopgap_words_and_its_old_lines_pass(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path,
        {"atlas/old.py": 'def f() -> None:\n    """Kept (ESO-12, live 2026-11-03)."""\n'},
    )
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/old.py",
        'def f() -> None:\n    """Kept (ESO-12, live 2026-11-03)."""\n    return None\n',
    )
    write(
        tmp_path,
        "atlas/a.py",
        '"""Where a CRM\'s stage sits on Atlas\'s ladder (old Atlas\'s mapVendorStage)."""\n'
        "\n"
        "\n"
        "def look() -> None:\n"
        '    """The unknown orders to look for now, oldest first."""\n'
        "\n"
        "\n"
        "def select() -> None:\n"
        '    """Temporarily select a synthetic private peer, then restore policy."""\n'
        "\n"
        "\n"
        "def placed() -> None:\n"
        '    """A legacy Office file becomes its Google kind; Twilio signs a legacy form."""\n',
    )
    assert problems(tmp_path) == []


def test_more_ways_of_telling_history_fail(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "# We used to sort by date; now we sort by name.\n"
        "x = 1\n"
        "# Previously this read the old table; it was changed in the rework.\n"
        "x = 2\n"
        "# Added for the hotfix.\n"
        "x = 3\n"
        "# Added in PR #140 to stop the double send (PR #141, left for later).\n"
        "x = 4\n"
        "# Kept for backwards compatibility.\n"
        "x = 5\n"
        "# Reviewer asked for this in round 2.\n"
        "x = 6\n"
        "# Section 4.2 of the work-areas spec says so.\n",
    )
    assert said(problems(tmp_path)) == [
        "We used to",
        "Previously",
        "hotfix",
        "Added in PR #140",
        "backwards compatibility",
        "Reviewer asked for this",
        "Section 4.2 of the work-areas spec",
    ]


def test_present_tense_facts_and_a_vendors_legacy_pass(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "# The engine is not on the network yet when the window opens.\n"
        "x = 1\n"
        "# Electron 33's crash: the backend doesn't flush yet when we quit, so we flush.\n"
        "x = 2\n"
        "# Legacy mode in the browser keeps cookies.\n"
        "x = 3\n"
        "# Microsoft's legacy auth endpoint still takes this.\n"
        "x = 4\n"
        "# The key used to sign the token; the previously selected row stays.\n"
        "x = 5\n"
        "# Section 3.6 of RFC 5322 says so; the OpenAPI spec names it.\n"
        "x = 6\n"
        "# Lines run to 100 (E501); pylint's R0913 counts arguments.\n"
        "x = 7\n"
        "# Previously inspected copies stay; the reviewer said the call is blocked.\n"
        "x = 8\n"
        "# A result card about PR #94's review; the engine doesn't have that message yet.\n"
        "def f() -> None:\n"
        '    """Message bodies remain temporary."""\n',
    )
    assert problems(tmp_path) == []


def test_the_checks_own_files_may_name_what_it_looks_for(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "scripts/workaround_comments.py", '"""A hack (R24), ESO-1, "used to"."""\n')
    write(tmp_path, "tests/scripts/test_check_changes_comments.py", "# A hack (R24), ESO-1.\n")
    assert problems(tmp_path) == []


def test_a_docstrings_stopgap_words_fail_but_for_now_and_temporarily_pass(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    on_github(tmp_path)
    write(
        tmp_path,
        "atlas/a.py",
        "def a() -> None:\n"
        '    """TODO: read the second key."""\n'
        "\n"
        "\n"
        "def b() -> None:\n"
        '    """A hack over the provider\'s empty page."""\n'
        "\n"
        "\n"
        "def c() -> None:\n"
        '    """A workaround: the provider drops the event."""\n'
        "\n"
        "\n"
        "def d() -> None:\n"
        '    """Kept for now until the migration runs."""\n'
        "\n"
        "\n"
        "def e() -> None:\n"
        '    """The orders to look for now, oldest first; temporarily held."""\n',
    )
    assert said(problems(tmp_path)) == ["TODO", "hack", "workaround", "for now"]
