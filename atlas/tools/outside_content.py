"""Whether a chat has read what others wrote (an email, a web page, a file, a Slack message, a
Subagent's report), which an Always allow send then meets Auto Review for
(docs/adr/2026-12-04-always-allow-sends-after-outside-content-are-reviewed.md). Read from the
session's whole stored history on every call (`session_reads`), every earlier turn included,
never kept on the run, so a restart, a retry or a resumed task reads exactly what its model had
read."""

from atlas.store import session_reads
from atlas.tools.declarations import from_others
from atlas.tools.tool_context import ToolContext


def read(context: ToolContext) -> bool:
    """Whether the call's chat has read outside content: its work didn't start from the user's
    own words (a Wake-up on an email, a routine's run, Atlas's own work, whose first message may
    carry what others wrote), or its session's history, the whole chat and not only this run,
    holds a result of a tool whose results are others' words (`declarations.from_others`): the
    model still sees an email read turns ago. A call outside any task has read it, as far as anyone
    can tell."""
    if not context.run.users_words:
        return True
    answered = session_reads.tools_answered(context.database, context.session_id)
    return any(from_others(name) for name in answered)
