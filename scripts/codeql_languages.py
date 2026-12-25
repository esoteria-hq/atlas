"""Which CodeQL language jobs a workflow run needs, from the files a pull request or push changed.

On scheduled runs, workflow_dispatch, unreadable diffs, or changes to the CodeQL workflow/config
itself, every language runs. On a pull request or push to main, only the languages whose analyzed
files changed run, so a Python or desktop change never waits on a macOS Swift build.

    python3 scripts/codeql_languages.py    writes `matrix=` and `has-languages=` to $GITHUB_OUTPUT

Standard library only, so the changes job needs no install.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass

# Paths ignored by .github/codeql/codeql-config.yml.
IGNORED_PREFIXES = (
    "tests/",
    "cloud_computer/tests/",
    "desktop/tests/",
    "desktop/native/conformance/",
    "infra/cloud-computer/conformance/",
    "evals/",
    ".claude/",
)

# Files whose change validates every CodeQL language.
CONFIG_FILES = frozenset(
    {
        ".github/workflows/codeql.yml",
        ".github/codeql/codeql-config.yml",
        "scripts/codeql_languages.py",
    }
)


@dataclass(frozen=True)
class LanguageJob:
    language: str
    runner: str
    build_mode: str

    def as_matrix_entry(self) -> dict[str, str]:
        return {
            "language": self.language,
            "runner": self.runner,
            "build-mode": self.build_mode,
        }


ALL_LANGUAGES: tuple[LanguageJob, ...] = (
    LanguageJob("actions", "ubuntu-24.04", "none"),
    LanguageJob("csharp", "ubuntu-24.04", "none"),
    LanguageJob("javascript-typescript", "ubuntu-24.04", "none"),
    LanguageJob("python", "ubuntu-24.04", "none"),
    LanguageJob("swift", "macos-15-intel", "manual"),
)

JS_TS_SUFFIXES = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".html")
JS_TS_FILES = frozenset({"desktop/package.json", "desktop/bun.lock"})
PYTHON_FILES = frozenset(
    {"pyproject.toml", "uv.lock", "cloud_computer/pyproject.toml", "cloud_computer/uv.lock"}
)


def _is_ignored(path: str) -> bool:
    return path.startswith(IGNORED_PREFIXES)


def _matches_language(language: str, path: str) -> bool:
    if language == "actions":
        return path.startswith((".github/workflows/", ".github/actions/"))
    if _is_ignored(path):
        return False
    if language == "csharp":
        return path.startswith("desktop/native/windows/") or path.endswith((".cs", ".csproj"))
    if language == "javascript-typescript":
        return path.endswith(JS_TS_SUFFIXES) or path in JS_TS_FILES
    if language == "python":
        return path.endswith(".py") or path in PYTHON_FILES
    if language == "swift":
        return path.startswith("desktop/native/mac/") or path.endswith(".swift")
    return False


def languages_for(changed: list[str] | None) -> list[LanguageJob]:
    """The CodeQL jobs to run for `changed`; None (non-PR or unreadable diff) runs every job."""
    if changed is None or any(path in CONFIG_FILES for path in changed):
        return list(ALL_LANGUAGES)
    return [
        job
        for job in ALL_LANGUAGES
        if any(_matches_language(job.language, path) for path in changed)
    ]


ZERO_SHA = "0" * 40


def _push_base() -> str | None:
    before = os.environ.get("PUSH_BEFORE", "").strip()
    if not before or before == ZERO_SHA:
        return None
    present = subprocess.run(
        ["git", "cat-file", "-e", f"{before}^{{commit}}"],
        capture_output=True,
        check=False,
    )
    if present.returncode != 0:
        subprocess.run(
            ["git", "fetch", "--quiet", "--depth=1", "origin", before],
            capture_output=True,
            check=False,
        )
    return before


def _changed_files() -> list[str] | None:
    event = os.environ.get("GITHUB_EVENT_NAME")
    if event == "pull_request":
        base = "HEAD^1"
    elif event == "push":
        base = _push_base()
        if base is None:
            return None
    else:
        return None
    result = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", base, "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        print(f"codeql_languages: diff failed, running all languages: {result.stderr.strip()}")
        return None
    return result.stdout.splitlines()


def main() -> int:
    selected = languages_for(_changed_files())
    names = ", ".join(job.language for job in selected) or "none"
    print(f"codeql_languages: selected {names}")
    matrix = json.dumps([job.as_matrix_entry() for job in selected])
    has_languages = "true" if selected else "false"
    lines = f"matrix={matrix}\nhas-languages={has_languages}\n"
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a") as file:
            file.write(lines)
    else:
        sys.stdout.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
