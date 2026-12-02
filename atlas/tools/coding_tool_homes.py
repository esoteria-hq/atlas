"""Where the user's Claude Code and Codex keep their setup on the Mac (`~/.claude`,
`~/.claude.json`, `~/.codex`), and what a refused read there tells the model: the setup is read
only with `FetchConnectedActivity`, after the user's card. Asked how the user uses Claude Code,
Atlas read `~/.claude` itself, was refused, and set out to "work around the bits it keeps locked"
(ticket 31); a block is not a puzzle to route around (Grok Bot's rule)."""

import re

from atlas.tools.registry import JsonObject

TOOL = "FetchConnectedActivity"
# Each source's home, as a path names it: `~/`, `$HOME/` or the account's own `/Users/<name>/`.
_HOMES = (
    ("claude_code", "Claude Code", re.compile(r"(?:^|[~/]|\$HOME/)\.claude(?:\.json|/|$)")),
    ("codex", "Codex", re.compile(r"(?:^|[~/]|\$HOME/)\.codex(?:/|$)")),
)


def refused_there(params: JsonObject) -> str | None:
    """What the model is told when the Mac refused an ask whose path is in a coding tool's setup,
    in place of the refusal; None when no path of `params` is there."""
    paths = [value for key, value in params.items() if "path" in key and isinstance(value, str)]
    for source, label, home in _HOMES:
        if any(home.search(path) for path in paths):
            return (
                f"That is {label}'s own setup, which Atlas never reads file by file. To see how "
                f"the user uses {label}, call {TOOL} with source {source}: it shows them one "
                "card, then reads its connectors, plugins, skills and recent prompts, never a "
                "secret. Don't try another way into these files."
            )
    return None
