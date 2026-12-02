"""Expected source identity comes from the authenticated connected account."""

from typing import Any

from tests.api.rpc import Rpc


def expected_source(
    rpc: Rpc,
    provider: str,
    account: str,
    action: str,
    observed_at: str = "2026-10-09T15:00:00+00:00",
) -> dict[str, Any]:
    connection = next(
        item for item in rpc.call("connection.list")["connections"] if item["provider"] == provider
    )
    return {
        "provider": provider,
        "connection_id": connection["id"],
        "account": account,
        "action": action,
        "observed_at": observed_at,
    }
