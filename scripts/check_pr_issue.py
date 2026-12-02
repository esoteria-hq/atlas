"""A PR's title starts with its Linear issue, `ESO-155: …`, so Linear links the two (AGENTS.md,
Issue tracker). Bots that open PRs (Renovate, Dependabot) are left out.

    PR_TITLE=... PR_AUTHOR=... python3 scripts/check_pr_issue.py     CI
    python3 scripts/check_pr_issue.py --title "ESO-155: …"          before opening a PR
"""

from __future__ import annotations

import argparse
import os
import re
import sys

ISSUE = re.compile(r"^ESO-\d+\b")


def problem(title: str, author: str) -> str | None:
    if author.endswith("[bot]"):
        return None
    if ISSUE.match(title.strip()):
        return None
    return (
        f"The PR title doesn't start with its Linear issue: {title!r}. Find or create the issue "
        "(team Esoteria) and start the title with its id, as in 'ESO-155: a reply's To fills "
        "with whom it answers' (AGENTS.md, Issue tracker)."
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", default=os.environ.get("PR_TITLE", ""))
    parser.add_argument("--author", default=os.environ.get("PR_AUTHOR", ""))
    args = parser.parse_args()
    found = problem(args.title, args.author)
    if found:
        print(found, file=sys.stderr)
        return 1
    print("The PR names its Linear issue.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
