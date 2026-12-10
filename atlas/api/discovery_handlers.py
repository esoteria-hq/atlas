"""Read initial-discovery coverage and record actual Home card visibility."""

from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.discovery import (
    DiscoveryAccount,
    DiscoveryFinding,
    DiscoveryParams,
    DiscoverySeenParams,
    DiscoverySeenResult,
    DiscoveryState,
    DiscoveryStatus,
)
from atlas.api.method_answers import rpc
from atlas.store import connections, first_discovery
from atlas.store.db import transaction

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def status(connection: "RpcConnection", params: DiscoveryParams) -> DiscoveryStatus:
    database = connection.database
    current = first_discovery.state(database)
    found = first_discovery.findings(database)
    accounts: list[DiscoveryAccount] = []
    pending = bool(first_discovery.batches(database))
    for account in first_discovery.accounts(database):
        source = connections.find_connection(database, account.connection_id)
        problem = account.problem or first_discovery.thread_problem(database, account.connection_id)
        if source is None or source.state != "connected":
            problem = "Mail access is unavailable; this coverage is incomplete."
        unchecked = bool(first_discovery.pending(database, account.connection_id, 1))
        pending = pending or unchecked
        accounts.append(
            DiscoveryAccount(
                connection_id=account.connection_id,
                address=source.address if source else "",
                checked=account.checked,
                complete=account.complete and problem is None and not unchecked,
                problem=problem,
            )
        )
    state: DiscoveryState = "investigating"
    if current.excluded:
        state = "excluded"
    elif current.started_at is None:
        state = "waiting"
    elif not config.proactivity_settings().enabled:
        state = "paused"
    elif found:
        state = "ready"
    elif any(a.problem for a in accounts):
        state = "partial" if any(a.checked for a in accounts) else "retry"
    elif accounts and all(a.complete for a in accounts) and not pending:
        state = "empty"
    return DiscoveryStatus(
        state=state,
        started_at=current.started_at,
        window_after=current.window_after,
        first_card_at=current.first_card_at,
        target_at=current.started_at + 1800 if current.started_at is not None else None,
        findings=[
            DiscoveryFinding(
                task_id=f.task_id,
                connection_id=f.connection_id,
                thread_id=f.thread_id,
                message_id=f.message_id,
                kind=f.kind,
                quote=f.quote,
                published_at=f.published_at,
                seen_at=f.seen_at,
            )
            for f in found
        ],
        accounts=accounts,
    )


async def seen(connection: "RpcConnection", params: DiscoverySeenParams) -> DiscoverySeenResult:
    database = connection.database
    found = next(
        (f for f in first_discovery.findings(database) if f.task_id == params.task_id), None
    )
    if found is None:
        return DiscoverySeenResult(recorded=False)
    with transaction(database):
        first_discovery.seen(database, params.task_id, connection.accounts.clock().timestamp())
    return DiscoverySeenResult(recorded=True)


DISCOVERY_ANSWERS = (
    rpc("discovery.status", status, "Read initial-discovery coverage and useful findings."),
    rpc("discovery.seen", seen, "Record actual Home visibility of a useful discovery."),
)
