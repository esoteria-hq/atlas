"""Which web lookups could carry what a run read out to a site, and so meet Auto Review before they
run (`AsItRuns.could_carry_out`,
docs/adr/2026-12-04-web-lookups-that-could-carry-data-out-are-reviewed.md). An address carries
nothing the run read when it is exactly one a web search returned as a result or picture, or one
the user wrote in this session (for a Subagent, in the chat whose work assigned it too): a site an
injected email names can't learn from such a fetch what the run read. Any other address (a query
string, a fragment, a page or host the run put together, a user name before the host) could, so
the reviewer reads it beside the user's words first. A search's words go to Atlas's search
provider, never to a site the run picks; only a search whose words hold a web address the run put
together is checked, in case the provider opens it. Read from the session's stored history on
every call (`session_reads`), so a restart or a retry decides the same."""

import re
from collections.abc import Iterable
from typing import cast
from urllib.parse import urlsplit

from atlas.store import session_reads, tasks
from atlas.tools.arguments import addresses, text
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import parse_arguments

# A host as DNS allows it. It starts only where no label or dot runs on before it, and each label
# and the label count are bounded, so a scan tries each start once and over a bounded stretch:
# unbounded, a long text without an address took time growing with its square.
_HOST = r"(?<![a-z0-9.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,126}[a-z]{2,63}"
# A web address as people and pages write it: with its scheme, or a host with or without a page.
_ADDRESS = re.compile(
    rf"(?:https?://)?{_HOST}(?::\d+)?(?:[/?#][^\s\"'<>]*)?",
    re.IGNORECASE,
)
# An address a search's words could make the provider open: with its scheme, or a host with a
# port, page, query or fragment (after a closing dot, too). A host alone is a word people search
# for.
_OPENABLE = re.compile(
    rf"https?://\S+|{_HOST}\.?(?::\d+|[/?#\\])\S*",
    re.IGNORECASE,
)
# Where an address's page, query or fragment starts after its host and port.
_PAGE_STARTS = re.compile(r"(?=[/?#])")
# What ends a sentence or closes a bracket after an address, never part of it.
_TRAILING = ".,;:!?)]}'\""


def fetch_could_carry_out(args: JsonObject, context: ToolContext) -> bool:
    """Whether a WebFetch call reads a page at an address no search found and the user didn't
    write: every address it names (`url`, or the older `urls`) must be one of those, or it meets
    the reviewer."""
    url = text(args, "url")
    asked = [url] if url else addresses(args, "urls")
    seen = _known(context)
    return any(_key(each) not in seen for each in asked)


def search_could_carry_out(args: JsonObject, context: ToolContext) -> bool:
    """Whether a WebSearch call's words hold a web address no search found and the user didn't
    write."""
    words = text(args, "search_term") or ""
    named = [found.group(0).rstrip(_TRAILING) for found in _OPENABLE.finditer(words)]
    if not named:
        return False
    seen = _known(context)
    return any(_key(each) not in seen for each in named)


def _known(context: ToolContext) -> frozenset[str]:
    """Every address the session's web searches found (their pages and pictures) and the user
    wrote, as `_key` writes them. A Subagent's session holds no words of the user's, so it also
    reads theirs in the chat whose work assigned it (its root task's session): an address the
    user typed carries nothing the run read, whichever run opens it."""
    database, session = context.database, context.session_id
    found = _found(session_reads.results_of(database, session, "WebSearch"))
    theirs = {session}
    if context.task is not None:
        theirs.add(tasks.root(database, context.task).session_id)
    said = _written(words for each in theirs for words in session_reads.users_words(database, each))
    return frozenset(key for each in [*found, *said] if (key := _key(each)) is not None)


def _found(results: Iterable[str]) -> Iterable[str]:
    """The addresses stored WebSearch results name as found: each result's page, each picture
    and the page it is on. Never the rest of a result, which echoes the words searched: a search
    for an address would otherwise make it one the search found."""
    for stored in results:
        answer = parse_arguments(stored) or {}
        for listed in ("results", "images"):
            entries: object = answer.get(listed)
            for each in cast(list[object], entries) if isinstance(entries, list) else ():
                if isinstance(each, dict):
                    entry = cast(JsonObject, each)
                    yield from (
                        entry[field]
                        for field in ("url", "page")
                        if isinstance(entry.get(field), str)
                    )


def _written(texts: Iterable[str]) -> Iterable[str]:
    """The web addresses written in `texts`, without what ends a sentence after one."""
    for each in texts:
        for found in _ADDRESS.finditer(each):
            yield found.group(0).rstrip(_TRAILING)


def _key(address: str) -> str | None:
    """An address as the site receives it, so two writings share a key only when they send the
    same request: the scheme in lower case (https for an address written without one) and no
    page read as `/`; the rest exactly as written, since any other change could tell the site
    something (a closing slash, `www.`, a closing dot, http for https, a capital in the host).
    None for no web address, and for one whose site the browser may read differently: a
    backslash, which Chrome reads as a slash where Python doesn't
    (`https://evil.example\\@known.example/` opens evil.example), or a user name before the host,
    which can carry what the run read to any site."""
    if "\\" in address:
        return None
    written = address if "://" in address else f"https://{address}"
    parts = urlsplit(written)
    if "@" in parts.netloc:
        return None
    try:
        _ = parts.port
    except ValueError:
        return None
    if not parts.hostname:
        return None
    scheme, rest = written.split("://", 1)
    host, *after = _PAGE_STARTS.split(rest, maxsplit=1)
    page = "".join(after)
    return f"{scheme.lower()}://{host}{page if page.startswith('/') else f'/{page}'}"
