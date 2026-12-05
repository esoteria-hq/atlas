"""check_changes fails an added comment that excuses a stopgap without naming the record that says
why it stays."""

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
FIX = f"fix the cause, or name the record that says why it stays in the same comment ({RECORDS})"


def test_an_added_comment_excusing_a_stopgap_without_its_record_fails(tmp_path: Path) -> None:
    # Each comment is on main today (14 Nov 2026) and points at nothing.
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
        "// TODO(engine ask 5): the display under the pointer until the helper can say which\n"
        "// display the front window is on (docs/adr/2026-11-06-capsule-at-pointer.md).\n"
        "const at = point();\n"
        "// A workaround for Electron's lost focus (https://github.com/acme/atlas/issues/41).\n"
        "const view = open();\n"
        "/* Off for now: docs/adr/2026-11-07-hacker-news-starts-on.md. */\n",
    )
    # Ordinary uses of the same words on main today, and UI copy, strings and code.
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
        "j = 10  # A hack (ESO-412).\n"
        "k = 11  # A hack: .scratch/cards/issues/01-real.md\n",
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
        f'atlas/a.py:11: a comment says "hack" and names no record: {FIX}',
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
    # Both on main today (14 Nov 2026), naming no record.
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
    found = problems(tmp_path) or []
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
