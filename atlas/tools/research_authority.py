"""Public research's fences that hold in every run: each provider dispatch rechecks its source is
still enabled and its connection still there
(docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md)."""

from collections.abc import Callable
from dataclasses import replace

from atlas import config
from atlas.authority import AuthorityChanged
from atlas.source_refs import current_sources
from atlas.store import (
    action_reviews,
    connections,
    open_item_checks,
    task_directions,
    tasks,
)
from atlas.text_security import redact
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.research_and_lookups import RESEARCH_SOURCES, SCRAPECREATORS_PRODUCTS
from atlas.tools.toolsets import GET_DYNAMIC_TOOLS


def preflight(name: str, arguments: JsonObject, context: ToolContext) -> None:
    """Fence stale Task and outcome authority before any handler can write local state."""
    if context.run.toolset == "financial":
        from atlas.store.financial_evidence import fence

        fence(context.database, context.session_id)
    if context.action.reviewed_card_id:
        action_reviews.check(
            context.database, context.action.reviewed_card_id, now=context.clock().timestamp()
        )
    elif context.run_state.task and not tasks.owned(
        context.database, context.run_state.task, now=context.clock().timestamp()
    ):
        raise AuthorityChanged("The research task stopped or lost ownership.")
    if context.run_state.task and not open_item_checks.allowed(
        context.database, context.run_state.task.id, name
    ):
        raise AuthorityChanged("This outcome is resolved or its automatic monitoring is inactive.")


_SWITCHED = frozenset({"hacker_news", "polymarket"})


def check_dispatch(name: str, arguments: JsonObject, context: ToolContext) -> None:
    """Recheck selected dependencies at actual provider requests, including pagination: a research
    tool's source (`research_and_lookups.RESEARCH_SOURCES`) is still switched on, or its connection
    is still there with its product on."""
    preflight(name, arguments, context)
    source = RESEARCH_SOURCES.get(name)
    if source is None:
        return
    if source in _SWITCHED:
        if not config.public_research_enabled(source):
            raise AuthorityChanged("This public research source was disabled.")
        return
    provider = "scrapecreators" if source in SCRAPECREATORS_PRODUCTS else source
    available = [
        c
        for c in connections.list_connections(context.database)
        if c.provider == provider and c.state == "connected"
    ]
    if selected := arguments.get("connection"):
        available = [c for c in available if c.id == selected]
    if provider == "scrapecreators":
        available = [c for c in available if c.settings.get(source) == "yes"]
    if provider == "reddit":
        config.reddit_access()
    if len(available) != 1:
        raise AuthorityChanged("The selected research connection changed or was removed.")


def dispatch_guard(name: str, arguments: JsonObject, context: ToolContext) -> Callable[[], None]:
    root = tasks.root(context.database, context.run_state.task) if context.run_state.task else None
    granted = task_directions.rep_instructions(context.database, root) if root else None

    def check() -> None:
        if context.decision.authority_guard:
            context.decision.authority_guard()
        if root and granted != task_directions.rep_instructions(context.database, root):
            raise AuthorityChanged("The user corrected the research scope before dispatch.")
        check_dispatch(name, arguments, context)

    return check


def financial_read_context(
    name: str, parsed: JsonObject, context: ToolContext
) -> tuple[ToolContext, bool]:
    """Fence financial work before scope selection and attach its engine-owned read effect."""
    financial = context.run.toolset == "financial"
    financial_read = financial and name not in {"SubmitFinancialFindings", GET_DYNAMIC_TOOLS}
    if financial:
        from atlas.tools.research_authority import preflight

        preflight(name, parsed, context)
    if financial_read:
        context = replace(
            context,
            action=replace(
                context.action,
                action_evidence={
                    "effect": "read",
                    "operation": name,
                    "enforced_by": "financial research capability set",
                },
            ),
        )
    return context, financial_read


def retain_financial_read(
    name: str, parsed: JsonObject, context: ToolContext, output: str, ok: bool
) -> None:
    """Retain successful scoped read evidence and recheck authority after an awaited result."""
    if (
        context.run.toolset == "financial"
        and name not in {"SubmitFinancialFindings", GET_DYNAMIC_TOOLS, "ListFinanceActions"}
        and ok
    ):
        from atlas.store import financial

        financial.remember(
            context.database,
            context.session_id,
            context.run_state.tool_call_id,
            redact(output),
            context.clock().timestamp(),
            current_sources(),
        )
        from atlas.tools.research_authority import preflight

        preflight(name, parsed, context)
