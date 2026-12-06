"""check_changes fails a change only on what it adds: grown files and functions, the old word."""

import json
import subprocess
import textwrap
from pathlib import Path

import pytest
from check_changes import problems

# The old word, spelled so this file itself passes the check.
OLD = "r" + "ep"


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def repo_on_main(root: Path, files: dict[str, str]) -> Path:
    """A repo whose origin/main holds `files`; the test then changes the working tree."""
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    for rel, text in files.items():
        write(root, rel, text)
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "base")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def function(name: str, body_lines: int) -> str:
    return f"def {name}():\n" + "    x = 1\n" * body_lines


def lines(count: int) -> str:
    return "x = 1\n" * count


def where(found: list[str] | None) -> list[list[str]]:
    """Each problem's file and line."""
    return [problem.split(":")[:2] for problem in found or []]


def test_an_unchanged_tree_passes(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/a.py": lines(900)})
    assert problems(tmp_path) == []


def test_a_file_growing_past_800_lines_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/a.py": lines(790)})
    write(tmp_path, "atlas/a.py", lines(810))
    assert problems(tmp_path) == [
        "atlas/a.py:1: file is 810 lines (limit 800, was 790): split it by topic into a sibling "
        "module"
    ]


def test_a_powershell_script_growing_past_800_lines_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"scripts/install-windows/code.ps1": "$x = 1\n" * 790})
    write(tmp_path, "scripts/install-windows/code.ps1", "$x = 1\n" * 810)
    assert where(problems(tmp_path)) == [["scripts/install-windows/code.ps1", "1"]]


def test_a_shell_script_growing_past_800_lines_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"scripts/install-unix/chrome.sh": "x=1\n" * 790})
    write(tmp_path, "scripts/install-unix/chrome.sh", "x=1\n" * 810)
    assert where(problems(tmp_path)) == [["scripts/install-unix/chrome.sh", "1"]]


def test_an_already_long_file_may_shrink_but_not_grow(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/a.py": lines(900), "atlas/b.py": lines(900)})
    write(tmp_path, "atlas/a.py", lines(850))
    write(tmp_path, "atlas/b.py", lines(901))
    assert [p.split(":")[0] for p in problems(tmp_path) or []] == ["atlas/b.py"]


def guide(words: int) -> str:
    """A guide of `words` words, 13 to a line as this repo's guides average."""
    full, left = divmod(words, 13)
    return ("word " * 12 + "word\n") * full + ("word " * left).rstrip() + "\n" * (left > 0)


def test_a_guide_is_measured_in_words_so_joining_its_lines_does_not_beat_the_cap(
    tmp_path: Path,
) -> None:
    line = "word " * 12 + "word"
    repo_on_main(tmp_path, {"desktop/AGENTS.md": f"{line}\n" * 900})
    write(tmp_path, "desktop/AGENTS.md", f"{line} {line}\n" * 50 + f"{line}\n" * 802)
    assert problems(tmp_path) == [
        "desktop/AGENTS.md:1: guide is 11726 words (limit 10000, was 11700): move words out to "
        "where they belong: a rule a tool can check becomes that check and one line citing it; "
        "what a module does is its first line; a topic's detail is a file the guide names; only a "
        "rule that needs judgment stays. Delete a line only when a check or the code already says "
        "it"
    ]


def test_a_guide_over_the_cap_may_trade_words_and_one_under_it_may_grow_to_it(
    tmp_path: Path,
) -> None:
    repo_on_main(
        tmp_path,
        {"AGENTS.md": guide(9990), "desktop/AGENTS.md": guide(10500), "atlas/AGENTS.md": guide(13)},
    )
    write(tmp_path, "AGENTS.md", guide(10000))
    write(tmp_path, "desktop/AGENTS.md", "sharper\n" + guide(10499).replace(" ", "\n", 40))
    write(tmp_path, "atlas/AGENTS.md", "word\n" * 900)
    write(tmp_path, "cloud_computer/AGENTS.md", guide(10001))
    assert where(problems(tmp_path)) == [["cloud_computer/AGENTS.md", "1"]]


def test_a_guide_that_is_a_symlink_fails_saying_a_guide_is_a_real_file(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"docs/guide.md": guide(13)})
    (tmp_path / "atlas").mkdir()
    (tmp_path / "atlas" / "AGENTS.md").symlink_to("../docs/guide.md")
    assert problems(tmp_path) == [
        "atlas/AGENTS.md:1: a guide is a real file, not a symlink: write its words in it, where "
        "the cap counts them"
    ]


def test_a_guides_topic_file_is_capped_like_a_guide_and_splits_by_topic(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"docs/guides/tools/vault.md": guide(9000)})
    write(tmp_path, "docs/guides/tools/vault.md", guide(10013))
    write(tmp_path, "docs/guides/tools/secure-form.md", guide(10000))
    write(tmp_path, "docs/specs/long.md", guide(20000))
    assert problems(tmp_path) == [
        "docs/guides/tools/vault.md:1: topic file is 10013 words (limit 10000, was 9000): split it "
        "by topic into files of their own, each named in its guide's map"
    ]


def test_a_new_long_function_fails_and_an_old_one_that_does_not_grow_passes(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {"atlas/a.py": function("old", 120)})
    write(tmp_path, "atlas/a.py", function("old", 120) + function("fresh", 101))
    assert problems(tmp_path) == [
        "atlas/a.py:122: fresh is 102 lines (limit 100): split it into named steps"
    ]


def test_a_long_function_that_grows_fails(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path, {"atlas/a.py": "class Card:\n" + textwrap.indent(function("send", 110), "    ")}
    )
    write(tmp_path, "atlas/a.py", "class Card:\n" + textwrap.indent(function("send", 115), "    "))
    assert problems(tmp_path) == [
        "atlas/a.py:2: Card.send is 116 lines (limit 100, was 111): split it into named steps"
    ]


def test_an_untracked_file_counts_as_added(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "tests/test_new.py", lines(801))
    assert problems(tmp_path) == [
        "tests/test_new.py:1: file is 801 lines (limit 800, was 0): split it by topic into a "
        "sibling module"
    ]


def test_an_added_line_saying_the_old_word_fails(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/a.py": "# the user's card\n"})
    write(tmp_path, "atlas/a.py", f"# the user's card\n# waits for the {OLD.title()}'s answer\n")
    assert problems(tmp_path) == [f'atlas/a.py:2: says "{OLD.title()}\'s": new words say "user"']


def test_old_lines_stored_values_and_marked_quotes_pass(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/a.py": f"# the {OLD}'s card\n"})
    write(
        tmp_path,
        "atlas/a.py",
        f"# the {OLD}'s card\n"
        f'holder = "{OLD}"\n'
        f'rpc.call("{OLD}.rename")\n'
        f"# he said: ask the {OLD}  allow-word: {OLD}\n"
        f"{OLD}_id = 1\n",
    )
    assert problems(tmp_path) == []


def test_an_adrs_file_name_is_an_identifier_and_keeps_the_old_word(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path,
        {
            f"docs/adr/2026-10-10-the-server-asks-the-{OLD}s-mac.md": "# An ADR\n",
            f"docs/adr/2026-10-12-the-{OLD}s-own-files.md": "# An ADR\n",
        },
    )
    write(
        tmp_path,
        "docs/guides/tools/mac.md",
        f"Asked of the Mac (`docs/adr/2026-10-10-the-server-asks-the-{OLD}s-mac.md`).\n"
        f"Moved from docs/adr/2026-10-12-the-{OLD}s-own-files.md, for the {OLD}.\n",
    )
    assert problems(tmp_path) == [f'docs/guides/tools/mac.md:2: says "{OLD}": new words say "user"']


def test_only_an_adr_on_the_base_keeps_the_old_word_in_its_file_name(tmp_path: Path) -> None:
    kept = f"docs/adr/2026-10-10-the-server-asks-the-{OLD}s-mac.md"
    repo_on_main(tmp_path, {kept: "# An ADR\n", f"docs/adr/old/2026-10-12-the-{OLD}s-files.md": ""})
    write(tmp_path, f"docs/adr/2026-11-14-the-{OLD}s-new-rule.md", "# A new ADR\n")
    write(
        tmp_path,
        "docs/guides/tools/mac.md",
        f"Asked of the Mac (`{kept}`).\n"
        f"Made today (`docs/adr/2026-11-14-the-{OLD}s-new-rule.md`).\n"
        f"Never made (`docs/adr/2026-10-11-the-{OLD}s-own-files.md`).\n"
        f"In a folder the docs check skips (`docs/adr/old/2026-10-12-the-{OLD}s-files.md`).\n",
    )
    assert where(problems(tmp_path)) == [
        ["docs/guides/tools/mac.md", "2"],
        ["docs/guides/tools/mac.md", "3"],
        ["docs/guides/tools/mac.md", "4"],
    ]


def test_scratch_notes_are_not_checked(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, ".scratch/notes/a.md", f"the {OLD} said\n" + lines(900))
    write(tmp_path, ".scratch/notes/probe.py", "# TODO: a hack for now\nimport os  # noqa\n")
    write(tmp_path, ".scratch/notes/probe.ts", "// a workaround, for now.\n")
    assert problems(tmp_path) == []


def test_a_user_facing_message_naming_the_servers_insides_fails(tmp_path: Path) -> None:
    # Live 2026-11-07 Settings › Vault read "the server's key file has no Vault key".
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/store/vault.py",
        'raise VaultUnavailable("The Vault needs the server\'s key file.")\n'
        'raise ValueError("Set SLACK_SIGNING_SECRET first.")\n',
    )
    write(tmp_path, "desktop/src/renderer/app/x.tsx", 'const said = "Atlas got HTTP 503.";\n')
    assert problems(tmp_path) == [
        'atlas/store/vault.py:1: a user reads "server\'s key": name what the user can do, and keep '
        "the server's detail for the log",
        'atlas/store/vault.py:2: a user reads "SLACK_SIGNING_SECRET": name what the user can do, '
        "and keep the server's detail for the log",
        'desktop/src/renderer/app/x.tsx:1: a user reads "HTTP 503": name what the user can do, '
        "and keep the server's detail for the log",
    ]


def test_logs_admin_lines_comments_and_other_code_may_name_the_servers_insides(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/store/vault.py",
        '"""The Vault, sealed under `ATLAS_VAULT_KEY` in the server\'s key file."""\n'
        'logger.warning("the server\'s key file has no ATLAS_VAULT_KEY")\n'
        "# the key file holds ATLAS_VAULT_KEY\n"
        'raise ModelNotSetUp(said, cause="DeepSeek refused DEEPSEEK_API_KEY")\n'
        'quoted = "the key file"  # allow-word: internals\n'
        'KEY_NAME = "ATLAS_VAULT_KEY"\n',
    )
    write(
        tmp_path,
        "desktop/src/renderer/app/settings/Secrets.tsx",
        '<input placeholder="STRIPE_API_KEY" />\n',
    )
    write(tmp_path, "infra/server/set_key.py", 'print("Wrote it to the key file.")\n')
    write(tmp_path, "atlas/tools/shell.py", 'DESCRIPTION = "Read $NAME as environment variables"\n')
    assert problems(tmp_path) == []


def test_an_added_suppression_without_its_rule_or_a_reason_fails_naming_the_form(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        "import os  # noqa\n"
        "import sys  # noqa: F401\n"
        "x = f()  # pyright: ignore\n"
        "y = g()  # pyright: ignore[reportUnknownMemberType]\n"
        "z = h()  # type: ignore[attr-defined] - mypy's code\n"
        "w = k()  # noqa: E501  # pyright: ignore[reportPrivateUsage] - the test's own state\n",
    )
    write(
        tmp_path,
        "desktop/src/main/a.ts",
        "// eslint-disable-next-line no-console\n"
        "/* eslint-disable */\n"
        "// eslint-disable-line -- the reason alone\n",
    )
    noqa = '"# noqa: E402 - browser_use reads the switches set above on import"'
    pyright = '"# pyright: ignore[reportPrivateUsage] - the test reads the state it built"'
    eslint = '"// eslint-disable-next-line no-console -- the CLI\'s only output"'
    assert problems(tmp_path) == [
        f'atlas/a.py:1: a bare "# noqa" silences every rule: name the one it silences and why, '
        f"as {noqa}",
        f'atlas/a.py:2: "# noqa: F401" says no reason: add " - <why, in a few words>" after its '
        f"rule, as {noqa}",
        f'atlas/a.py:3: a bare "# pyright: ignore" silences every rule: name the one it silences '
        f"and why, as {pyright}",
        f'atlas/a.py:4: "# pyright: ignore[reportUnknownMemberType]" says no reason: add " - '
        f'<why, in a few words>" after its rule, as {pyright}',
        f'atlas/a.py:5: pyright here doesn\'t read "# type: ignore[attr-defined]": write "# '
        f'pyright: ignore[<its rule>] - <why>" instead, as {pyright}',
        f'atlas/a.py:6: "# noqa: E501" says no reason: add " - <why, in a few words>" after its '
        f"rule, as {noqa}",
        f'desktop/src/main/a.ts:1: "eslint-disable-next-line" needs its rule and, after " -- ", '
        f"why in a few words, as {eslint}",
        f'desktop/src/main/a.ts:2: "eslint-disable" needs its rule and, after " -- ", why in a '
        f"few words, as {eslint}",
        f'desktop/src/main/a.ts:3: "eslint-disable-line" needs its rule and, after " -- ", why in '
        f"a few words, as {eslint}",
    ]


def test_suppressions_naming_their_rule_and_reason_and_old_lines_pass(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {"atlas/old.py": "import os  # noqa\n"})
    write(tmp_path, "atlas/old.py", "import os  # noqa\nimport sys\n")
    write(
        tmp_path,
        "atlas/a.py",
        "import os  # noqa: F401 - re-exported for the plugins\n"
        "x = f()  # pyright: ignore[reportPrivateUsage, reportUnknownMemberType] - its own state\n"
        "y = g()  # noqa: E501 - a long URL  # pyright: ignore[reportAny] - JSON is untyped\n"
        'SAID = "write # noqa: E402 or # type: ignore in a string"\n'
        "# a comment that says type: ignore in passing\n",
    )
    write(
        tmp_path,
        "desktop/src/main/a.ts",
        "// eslint-disable-next-line no-console, no-alert -- the CLI's only output\n"
        "/* eslint-disable no-console -- a script's only output */\n"
        "// eslint-enable no-console\n",
    )
    assert problems(tmp_path) == []


def test_a_reason_is_a_few_words_after_the_documented_separator(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        "import os  # noqa: E402 xx\n"
        "import sys  # noqa: E402 - xx\n"
        "import re  # noqa: E402 (set above first)\n"
        "import io  # noqa: E402 - the switches above are read on import\n",
    )
    write(tmp_path, "desktop/src/main/a.ts", "// eslint-disable-next-line no-console -- xx yy\n")
    assert where(problems(tmp_path)) == [
        ["atlas/a.py", "1"],
        ["atlas/a.py", "2"],
        ["atlas/a.py", "3"],
        ["desktop/src/main/a.ts", "1"],
    ]


def test_turning_a_check_down_for_a_whole_file_needs_a_reason_or_is_refused(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        "atlas/a.py",
        "# pyright: basic\n"
        "# pyright: standard\n"
        "# pyright: reportPrivateUsage=false, reportUnknownMemberType=warning\n"
        "# pyright: strict, reportUnusedImport=true\n",
    )
    write(
        tmp_path,
        "desktop/src/main/a.ts",
        '/* eslint no-console: "off" */\n'
        "/* eslint no-console: 0, eqeqeq: [1] */\n"
        '/* eslint no-console: "off" -- the CLI\'s only output */\n'
        '/* eslint eqeqeq: "error" */\n',
    )
    found = problems(tmp_path) or []
    assert where(found) == [
        ["atlas/a.py", "1"],
        ["atlas/a.py", "2"],
        ["atlas/a.py", "3"],
        ["desktop/src/main/a.ts", "1"],
        ["desktop/src/main/a.ts", "2"],
    ]
    assert "suppress only the lines that need it" in found[0]
    assert 'say why in a few words after " -- "' in found[3]


def test_stubs_jsx_and_python_scripts_without_an_extension_are_read(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "atlas/a.pyi", "x: int  # noqa\n")
    write(tmp_path, "desktop/src/renderer/a.jsx", "// eslint-disable-next-line\n")
    write(tmp_path, "scripts/tool", "#!/usr/bin/env python3\nimport os  # noqa\n")
    write(tmp_path, "scripts/run", "#!/bin/sh\necho hi  # noqa\n")
    assert where(problems(tmp_path)) == [
        ["atlas/a.pyi", "1"],
        ["desktop/src/renderer/a.jsx", "1"],
        ["scripts/tool", "2"],
    ]


def on_github(root: Path, url: str = "https://github.com/acme/atlas.git") -> None:
    """Record `url` as the repo's GitHub remote, as a clone of it does."""
    git(root, "remote", "add", "origin", url)


FIX = (
    "fix the cause, or name the record that says why it stays in the same comment (an ADR in "
    "docs/adr/ or a link to an issue or pull request of acme/atlas)"
)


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
        {"docs/adr/2026-11-01-real.md": "# Real\n"},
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
        "h = 8  # A hack (https://github.com/Acme/Atlas/pull/7).\n",
    )
    assert problems(tmp_path) == [
        f'atlas/a.py:1: a comment says "hack" and names docs/adr/made-up.md, which isn\'t in the '
        f"repo: {FIX}",
        f'atlas/a.py:2: a comment says "hack" and names docs/adr/2026-01-01-nothing.md, which '
        f"isn't in the repo: {FIX}",
        f'atlas/a.py:3: a comment says "hack" and names https://x.y/issues/1, which isn\'t an '
        f"issue or pull request of acme/atlas: {FIX}",
        f'atlas/a.py:4: a comment says "hack" and names '
        f"https://github.com/electron/electron/issues/41000, which isn't an issue or pull request "
        f"of acme/atlas: {FIX}",
    ]


def test_with_no_github_remote_only_a_record_file_says_why_a_stopgap_stays(
    tmp_path: Path,
) -> None:
    repo_on_main(tmp_path, {})
    write(tmp_path, "atlas/a.py", "x = 1  # A hack: https://github.com/acme/atlas/issues/12\n")
    assert problems(tmp_path) == [
        'atlas/a.py:1: a comment says "hack" and names https://github.com/acme/atlas/issues/12, '
        "which can't be checked (this checkout records no GitHub remote): fix the cause, or name "
        "the record that says why it stays in the same comment (an ADR in docs/adr/)"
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


def test_files_ruff_skips_are_not_read(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path,
        {
            "pyproject.toml": '[tool.ruff]\nextend-exclude = [".claude", "tests/**/fixtures", '
            '"skills/kept-*"]\n'
        },
    )
    kept = "x = f()  # type: ignore[arg-type]\n"
    write(tmp_path, ".claude/skills/a/seed.py", kept)
    write(tmp_path, "skills/kept-forge/tests/test_env.py", kept)
    write(tmp_path, "tests/api/fixtures/made.py", kept)
    write(tmp_path, "skills/other/a.py", kept)
    assert where(problems(tmp_path)) == [["skills/other/a.py", "1"]]


def page_effects(**counts: int) -> str:
    """desktop/page-effects.json listing `counts` by page file name under src/renderer/app/."""
    files = {f"src/renderer/app/{name}.tsx": count for name, count in counts.items()}
    return json.dumps({"about": "", "files": files})


APP = "desktop/src/renderer/app"


def test_page_effects_may_go_down_or_move_but_never_rise(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path,
        {
            "desktop/page-effects.json": page_effects(Home=2, Rail=1),
            f"{APP}/Home.tsx": "",
            f"{APP}/Rail.tsx": "",
        },
    )
    write(tmp_path, f"{APP}/Pane.tsx", "")
    write(tmp_path, "desktop/page-effects.json", page_effects(Home=1, Pane=2))
    assert problems(tmp_path) == []

    write(tmp_path, "desktop/page-effects.json", page_effects(Home=2, Rail=1, Pane=1))
    assert problems(tmp_path) == [
        "desktop/page-effects.json:1: page code's effects total 4, was 3: a page holds no new "
        "effect, so put it in a shared hook (lint names where) and keep the counts as they were"
    ]


def test_a_page_effects_line_naming_a_file_that_is_gone_fails(tmp_path: Path) -> None:
    repo_on_main(
        tmp_path,
        {"desktop/page-effects.json": page_effects(Home=2), f"{APP}/Home.tsx": ""},
    )
    (tmp_path / APP / "Home.tsx").unlink()
    assert problems(tmp_path) == [
        'desktop/page-effects.json:1: "src/renderer/app/Home.tsx" is gone: delete its line, '
        "or move it to the file's new path"
    ]


@pytest.mark.parametrize(
    "text",
    [
        "{",
        '{"about": ""}',
        '{"files": {"src/renderer/app/Home.tsx": "1"}}',
        '{"files": {"src/renderer/app/Home.tsx": true}}',
    ],
)
def test_a_broken_page_effects_json_fails_with_its_shape(tmp_path: Path, text: str) -> None:
    repo_on_main(
        tmp_path,
        {"desktop/page-effects.json": page_effects(Home=2), f"{APP}/Home.tsx": ""},
    )
    write(tmp_path, "desktop/page-effects.json", text)
    assert problems(tmp_path) == [
        "desktop/page-effects.json:1: page-effects.json is not the shape lint reads: write it as "
        'JSON {"about": "<why>", "files": {"src/renderer/app/<file>": <its effects, a whole '
        "number above 0>}}"
    ]


def test_the_page_effects_rules_are_never_suppressed_even_with_a_reason(tmp_path: Path) -> None:
    repo_on_main(tmp_path, {})
    write(
        tmp_path,
        f"{APP}/home/Home.tsx",
        "// eslint-disable-next-line page-effects/no-new-effect -- the panel's own height\n"
        "/* eslint-disable page-effects/no-new-effect -- moved here from the trail */\n"
        "useEffect(f); // eslint-disable-line no-console, page-effects/no-new-effect -- it stays\n"
        '/* eslint page-effects/no-new-effect: "off" -- moved here from the trail */\n'
        '/* eslint page-effects/no-new-effect: ["error", {"counts": "mine.json"}] -- my own */\n'
        "// eslint-disable-next-line page-effects/no-effect-wrapper -- a mount hook for all\n"
        "// eslint-disable-next-line no-console -- unlike page-effects/no-new-effect, it may\n",
    )
    never = (
        '"page-effects/{}" is never turned off: put the effect in a shared hook in '
        "src/renderer/lib/ named for the one outside thing it follows, its callback written in "
        "place (as useNow follows the clock), and call that hook from the page"
    )
    assert problems(tmp_path) == [
        f"{APP}/home/Home.tsx:{line}: {never.format(rule)}"
        for line, rule in [
            (1, "no-new-effect"),
            (2, "no-new-effect"),
            (3, "no-new-effect"),
            (4, "no-new-effect"),
            (5, "no-new-effect"),
            (6, "no-effect-wrapper"),
        ]
    ]
