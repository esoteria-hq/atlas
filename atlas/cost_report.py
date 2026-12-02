"""`atlas cost`: what this profile's runs cost per completed run, with their Subagents and side
calls; where the money went, by the part of the request it paid for and how it was billed; what
paid research cost beside the model (Perplexity's web search, Tavily's page reads), in all and by
kind of run; and how often each tool is called and fails. Read from the runs, their Traces and the
research charges."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import cast

from atlas.harness import session_context
from atlas.harness.compression_text import SUMMARY_PREFIX
from atlas.harness.pricing import PRICES, Billing
from atlas.integrations.json_shapes import json_list
from atlas.store import trace_texts
from atlas.store.usage import Usage

_DAY = 24 * 60 * 60
_BILLED: tuple[Billing, ...] = ("cached", "cache_write", "uncached", "output")
# The run calls whose requests are split by part; any other call is one of its kind's side calls.
_RUN_CALLS = frozenset({"run", "task_checkpoint"})
_EVIDENCE = '{"atlas_context_evidence"'
_STATIC = frozenset({"system prompt", "tool definitions"})


@dataclass
class _Kind:
    """One kind of top-level run (its toolset), with everything its runs' trees called."""

    runs: int = 0
    answered: int = 0
    calls: int = 0
    billed: dict[Billing, float] = field(default_factory=lambda: dict.fromkeys(_BILLED, 0.0))
    research: float = 0.0


@dataclass
class _Spend:
    """Every call's cost by source and billing type, and the run calls' input tokens: all of them
    (`sent`), those read from the cache, and those the system prompt and tools took."""

    sources: dict[str, dict[Billing, float]] = field(
        default_factory=lambda: defaultdict(lambda: dict.fromkeys(_BILLED, 0.0))
    )
    calls: int = 0
    sent: int = 0
    cached: int = 0
    static: int = 0


@dataclass
class _Tool:
    runs: set[str] = field(default_factory=set[str])
    calls: int = 0
    errors: int = 0


def report(database: sqlite3.Connection, *, days: int, now: float) -> list[str]:
    """The report's lines for the runs started in the last `days` days up to `now` (Unix seconds),
    and every model call made in that time."""
    since = now - days * _DAY
    roots = _roots(database, since)
    kinds = _kinds(database, roots, since)
    spend = _sources(database, since)
    sources = spend.sources
    total = sum(sum(each.values()) for each in sources.values())
    calls = spend.calls or 1
    research = _research(database, since)
    return [
        f"Cost over the last {days} day{'' if days == 1 else 's'}: {len(set(roots.values()))}"
        f" runs, ${total:.5f} in all",
        f"Run calls: {spend.calls}, each sending {spend.sent // calls:,} input tokens on average"
        f" ({spend.static // calls:,} of them system prompt and tool definitions),"
        f" {_share(spend.cached, spend.sent)} read from the cache",
        f"Paid research: ${sum(row[4] for row in research):.5f} in all, beside the model calls",
        "",
        "Per run, by kind and the token trials it ran under (each top-level run with its"
        " Subagents and side calls):",
        f"  {'kind':<18} {'runs':>4}{'answered':>9}{'calls/run':>10}{'$/answered run':>16}"
        f"  {'cached':>7}{'written':>8}{'uncached':>9}{'output':>7}{'research $':>11}",
        *(_kind_line(name, kind) for name, kind in sorted(kinds.items(), key=_by_cost)),
        "",
        "Where the money went (each call's tokens split by the bytes of each part, the prefix"
        " read from the cache first):",
        f"  {'source':<26}{'cached':>10}{'written':>10}{'uncached':>10}{'output':>10}"
        f"{'total $':>10}{'share':>8}",
        *(
            _source_line(name, billed, total)
            for name, billed in sorted(sources.items(), key=lambda item: -sum(item[1].values()))
        ),
        "",
        "Paid research by provider (calls charged per unit, an unsettled one at its reserve):",
        f"  {'provider':<12}{'operation':<20}{'calls':>7}{'units':>8}{'$':>10}",
        *(
            f"  {provider:<12}{operation:<20}{count:>7}{units:>8}{usd:>10.5f}"
            for provider, operation, count, units, usd in research
        ),
        *([] if research else ["  none"]),
        "",
        "Tools (share of top-level runs calling each at least once, calls, failed calls):",
        f"  {'tool':<28}{'runs':>6}{'calls':>7}{'failed':>8}",
        *_tool_lines(database, roots, since),
    ]


def _research(database: sqlite3.Connection, since: float) -> list[tuple[str, str, int, int, float]]:
    """Each research provider's paid calls since `since` (Perplexity's web search and Tavily's
    page reads among them), by operation: calls, units and dollars, most spent first; a call not
    yet settled counts at the units and amount it reserved."""
    rows = database.execute(
        "SELECT r.provider, r.operation, COUNT(*), SUM(COALESCE(r.provider_units, r.unit_bound)),"
        " SUM(COALESCE(c.actual_usd, c.amount)) FROM research_charges r JOIN call_allowances c"
        " ON c.id = r.reservation_id WHERE c.created_at >= ? GROUP BY r.provider, r.operation"
        " ORDER BY 5 DESC",
        (since,),
    )
    return [(str(p), str(o), int(n), int(u), float(d)) for p, o, n, u, d in rows]


def print_report(
    database: sqlite3.Connection, *, days: int, now: float, out: Callable[[str], None] = print
) -> None:
    for line in report(database, days=days, now=now):
        out(line)


def _roots(database: sqlite3.Connection, since: float) -> dict[str, str]:
    """Each run in the window's trees, Subagents' runs included, and the top-level run it is in."""
    rows = database.execute("SELECT id, parent_run_id, started_at FROM runs").fetchall()
    parent = {run_id: parent_id for run_id, parent_id, _ in rows}
    started = {run_id: started_at for run_id, _, started_at in rows}

    def root(run_id: str) -> str:
        # A run whose assigning run is gone with its deleted session heads its own tree.
        seen = {run_id}
        while (up := parent.get(run_id)) and up in parent and up not in seen:
            seen.add(up)
            run_id = up
        return run_id

    return {run_id: top for run_id in parent if started[top := root(run_id)] >= since}


def _kinds(database: sqlite3.Connection, roots: dict[str, str], since: float) -> dict[str, _Kind]:
    kinds: dict[str, _Kind] = defaultdict(_Kind)
    top = set(roots.values())
    toolsets: dict[str, str] = {}
    for run_id, toolset, version, ending in database.execute(
        "SELECT id, toolset, prompt_version, ending FROM runs"
    ):
        if run_id in top:
            # Runs under token trials (`prompt.prompt_version`) apart from the default's.
            trials = (version or "").partition("+")[2]
            toolsets[run_id] = name = f"{toolset} +{trials}" if trials else toolset
            kinds[name].runs += 1
            kinds[name].answered += ending == "answered"
    for run_id, model, usage in _calls(database, since):
        if (root := roots.get(run_id)) is None:
            continue
        kind = kinds[toolsets[root]]
        kind.calls += 1
        for billing, cost in _parts(model, usage).items():
            kind.billed[billing] += cost
    for run_id, usd in _research_by_run(database, since):
        if (root := roots.get(run_id)) is not None:
            kinds[toolsets[root]].research += usd
    return kinds


def _research_by_run(database: sqlite3.Connection, since: float) -> Iterable[tuple[str, float]]:
    """Each paid research call since `since` with the run it was made in; one kept before charges
    named their run counts toward its task's first run."""
    return database.execute(
        "SELECT COALESCE(r.run_id,(SELECT id FROM runs WHERE task_id=c.task_id ORDER BY"
        " started_at LIMIT 1)), COALESCE(c.actual_usd, c.amount) FROM research_charges r"
        " JOIN call_allowances c ON c.id = r.reservation_id WHERE c.created_at >= ?",
        (since,),
    )


def _calls(database: sqlite3.Connection, since: float) -> Iterable[tuple[str, str, Usage]]:
    """Every traced call made in a run since `since` (a run in the window calls nothing before
    it), with its run, model and usage."""
    rows = database.execute(
        "SELECT run_id, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens,"
        " reasoning_tokens, cost_usd FROM trace_calls WHERE run_id IS NOT NULL AND started_at >= ?",
        (since,),
    )
    for run_id, model, *usage in rows:
        yield run_id, model, Usage(*usage)


def _sources(database: sqlite3.Connection, since: float) -> _Spend:
    """Every call since `since`, costed by source and billing type."""
    spend = _Spend()
    sources = spend.sources
    parts = _Parts(database)
    rows = database.execute(
        "SELECT kind, model, request, input_tokens, cached_tokens, cache_write_tokens,"
        " output_tokens, reasoning_tokens, cost_usd FROM trace_calls WHERE started_at >= ?",
        (since,),
    )
    for kind, model, request, *counts in rows:
        usage = Usage(*counts)
        billed = _parts(model, usage)
        reasoning = usage.reasoning_tokens / usage.output_tokens if usage.output_tokens else 0
        sources["output: reasoning"]["output"] += billed["output"] * reasoning
        sources["output: answer and calls"]["output"] += billed["output"] * (1 - reasoning)
        if kind not in _RUN_CALLS:
            for billing in ("cached", "cache_write", "uncached"):
                sources[f"side call: {kind or 'unrecorded'}"][billing] += billed[billing]
            continue
        pieces = parts.of(json.loads(request))
        sent = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
        size = sum(each for _, each in pieces) or 1
        spend.calls += 1
        spend.sent += sent
        spend.cached += usage.cached_tokens
        spend.static += round(sent * sum(each for name, each in pieces if name in _STATIC) / size)
        for source, billing, cost in _split(pieces, usage, billed):
            sources[source][billing] += cost
    return spend


def _split(
    pieces: list[tuple[str, int]], usage: Usage, billed: dict[Billing, float]
) -> Iterable[tuple[str, Billing, float]]:
    """Each piece's share of the call's input cost: its tokens in proportion to its bytes, the
    first `cached_tokens` of them cached and the rest written and uncached as the call was."""
    size = sum(each for _, each in pieces)
    sent = usage.input_tokens + usage.cached_tokens + usage.cache_write_tokens
    if not size or not sent:
        return
    rest = usage.input_tokens + usage.cache_write_tokens
    cached_left = usage.cached_tokens
    for source, each in pieces:
        tokens = each / size * sent
        from_cache = min(tokens, cached_left)
        cached_left -= from_cache
        if usage.cached_tokens:
            yield source, "cached", billed["cached"] * from_cache / usage.cached_tokens
        if rest:
            yield source, "cache_write", billed["cache_write"] * (tokens - from_cache) / rest
            yield source, "uncached", billed["uncached"] * (tokens - from_cache) / rest


class _Parts:
    """A traced request as its parts in the order sent, each named by its source, with its size
    in bytes; each stored text is read once."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database
        self._known: dict[str, tuple[str, int]] = {}

    def of(self, request: dict[str, object]) -> list[tuple[str, int]]:
        named: list[tuple[str | None, object]] = [
            ("system prompt", request.get("instructions")),
            ("tool definitions", request.get("tools")),
            *((None, item) for item in json_list(request.get("input"))),
        ]
        return [
            self._piece(source, fingerprint)
            for source, ref in named
            if (fingerprint := _fingerprint(ref)) is not None
        ]

    def _piece(self, source: str | None, fingerprint: str) -> tuple[str, int]:
        if fingerprint not in self._known:
            text = trace_texts.text_of(self._database, fingerprint)
            self._known[fingerprint] = (source or _source(text), len(text.encode()))
        return self._known[fingerprint]


def _fingerprint(ref: object) -> str | None:
    """The stored text a traced body names in place of `ref`'s words (`traces._kept`)."""
    if not isinstance(ref, dict):
        return None
    fingerprint = cast(dict[str, object], ref).get(trace_texts.REF)
    return fingerprint if isinstance(fingerprint, str) else None


def _source(text: str) -> str:
    item = json.loads(text)
    match item.get("type"), item.get("role"):
        case "reasoning", _:
            return "reasoning (history)"
        case "function_call", _:
            return "tool calls (history)"
        case "function_call_output", _:
            return "tool results"
        case _, "developer" if str(item.get("content")).startswith(session_context.OPEN):
            return "session context"
        case _, "developer":
            return "task note (trusted)"
        case _, "assistant":
            return "assistant replies"
        case _:
            content = item.get("content")
            words = content if isinstance(content, str) else json.dumps(content)
            if words.startswith(_EVIDENCE):
                return "task note (evidence)"
            if words.startswith(SUMMARY_PREFIX[:30]):
                return "compaction summaries"
            return "user messages"


def _parts(model: str, usage: Usage) -> dict[Billing, float]:
    price = PRICES.get(model)
    if price is None:
        # A model with no list price is never called (`price_of`); a Trace from before a price
        # was dropped is costed as recorded, all as uncached input.
        return {**dict.fromkeys(_BILLED, 0.0), "uncached": usage.cost_usd}
    return price.parts(usage)


def _tool_lines(database: sqlite3.Connection, roots: dict[str, str], since: float) -> list[str]:
    tools: dict[str, _Tool] = defaultdict(_Tool)
    for run_id, name, ok, failed in database.execute(
        "SELECT run_id, name, ok, failed_in_its_result FROM trace_tool_calls WHERE started_at >= ?",
        (since,),
    ):
        if (root := roots.get(run_id)) is None:
            continue
        tools[name].runs.add(root)
        tools[name].calls += 1
        tools[name].errors += not ok or bool(failed)
    top = len(set(roots.values()))
    return [
        f"  {name:<28}{_share(len(tool.runs), top):>6}{tool.calls:>7}"
        f"{_share(tool.errors, tool.calls):>8}"
        for name, tool in sorted(tools.items(), key=lambda item: (-item[1].calls, item[0]))
    ]


def _kind_line(name: str, kind: _Kind) -> str:
    total = sum(kind.billed.values())
    per_answered = f"${total / kind.answered:.5f}" if kind.answered else "-"
    return (
        f"  {name:<18} {kind.runs:>4}{kind.answered:>9}{kind.calls / kind.runs:>10.1f}"
        f"{per_answered:>16}  "
        + "".join(
            f"{_share(kind.billed[billing], total):>{width}}"
            for billing, width in zip(_BILLED, (7, 8, 9, 7), strict=True)
        )
        + f"{f'${kind.research:.5f}':>11}"
    )


def _source_line(name: str, billed: dict[Billing, float], total: float) -> str:
    cost = sum(billed.values())
    shown = 100 * cost / total if total else 0.0
    return (
        f"  {name:<26}"
        + "".join(f"{billed[billing]:>10.5f}" for billing in _BILLED)
        + f"{cost:>10.5f}{shown:>7.1f}%"
    )


def _by_cost(item: tuple[str, _Kind]) -> float:
    return -sum(item[1].billed.values())


def _share(part: float, whole: float) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "0%"
