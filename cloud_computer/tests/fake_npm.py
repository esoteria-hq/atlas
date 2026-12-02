#!/usr/bin/env python3
"""A stand-in for `npm ci --prefix DIR …` installing the user's Claude Code or Codex from the
lockfile copied into DIR: it links `tests/fake_claude_code.py` in as `DIR/node_modules/.bin/claude`
(or `tests/fake_codex.py` as `codex`, for a package naming Codex) and counts each install in
`$HOME/fake-npm-installs`. A lockfile holding "unreachable" fails, as npm does when the registry
can't be reached."""

import os
import sys
from pathlib import Path


def main() -> int:
    prefix = Path(sys.argv[sys.argv.index("--prefix") + 1])
    if "unreachable" in (prefix / "package-lock.json").read_text():
        print("npm error network request to https://registry.npmjs.org failed", file=sys.stderr)
        return 1
    count = Path(os.environ["HOME"]) / "fake-npm-installs"
    count.write_text(str(int(count.read_text()) + 1 if count.is_file() else 1))
    binaries = prefix / "node_modules" / ".bin"
    binaries.mkdir(parents=True)
    if "codex" in (prefix / "package.json").read_text():
        (binaries / "codex").symlink_to(Path(__file__).with_name("fake_codex.py"))
    else:
        (binaries / "claude").symlink_to(Path(__file__).with_name("fake_claude_code.py"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
