"""A message Atlas writes never says a file goes with it unless one does. Every tool that writes
an email, Slack message or text takes the message's words (`body`) beside its files
(`attachments`), so dispatch checks each call of such a tool (`applies`) before any card or draft:
words that say something is attached, with no file to attach, are refused, saying how to fix it.
Live, Dana's reply said "the executed copy is attached" with nothing attached (run
2026-11-16-08-01-58-31479). Words about a file someone else sent ("the contract you attached"), a
file to come, or a quoted line ("> I've attached") say nothing goes with this message."""

import re
from typing import cast

from atlas.tools.declarations import Declaration, JsonObject

# Words saying a file goes with this message: it is attached or enclosed, the writer attached or
# is attaching it, or the reader is pointed at it.
_SAYS_ATTACHED = re.compile(
    r"\b(?:"
    r"(?:is|are)\s+(?:attached|enclosed)"
    r"|i(?:'ve|’ve| have)\s+(?:attached|enclosed)"
    r"|i(?:'m|’m| am)\s+attaching"
    r"|attached\s+(?:is|are|here|below|you(?:'ll|’ll| will)\s+find)"
    r"|(?:please\s+)?(?:find|see)\s+(?:the\s+)?attached"
    r"|attaching\s+(?:the|a|an|our|my|it|them)\b"
    r"|^\s*attached\s*:"
    r")",
    re.IGNORECASE | re.MULTILINE,
)
# Shorthand that ends a clause on the word ("renewal attached.", "signed copy attached, thanks"),
# unless the word before it says someone else attached it.
_ENDS_ON_ATTACHED = re.compile(
    r"\b(\w+)\s+attached\b(?=\s*(?:[.,;!?)]|$))", re.IGNORECASE | re.MULTILINE
)
_SOMEONE_ELSE = frozenset({"you", "they", "he", "she", "who", "had", "has", "have", "was", "were"})


def applies(tool: Declaration) -> bool:
    """Whether calls of `tool` write a message that can carry files: it takes both the words and
    the attachments."""
    parameters = cast(JsonObject, tool.schema.get("parameters") or {})
    return {"body", "attachments"} <= set(cast(JsonObject, parameters.get("properties") or {}))


def refusal(args: JsonObject) -> str | None:
    """Why the message `args` describe is refused: its words say a file goes with it and it has
    none to attach. None when it has files, or its words claim none."""
    if args.get("attachments"):
        return None
    words = "\n".join(
        line
        for line in str(args.get("body") or "").splitlines()
        if not line.lstrip().startswith(">")
    )
    said = _claim(words)
    if said is None:
        return None
    return (
        f'Nothing was drafted or sent: the words say a file goes with this message ("{said}"), '
        "but attachments names none. Attach the file with attachments, or, when there is no file "
        "to send, take that line out and say instead what holds (where the document is, or that "
        "it will follow)."
    )


def _claim(words: str) -> str | None:
    """The words in `words` that say a file goes with the message; None when none do."""
    if said := _SAYS_ATTACHED.search(words):
        return said[0]
    return next(
        (
            ended[0]
            for ended in _ENDS_ON_ATTACHED.finditer(words)
            if ended[1].lower() not in _SOMEONE_ELSE
        ),
        None,
    )
