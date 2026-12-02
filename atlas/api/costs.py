"""Expose billing categories without presenting infrastructure estimates as AWS invoices."""

from atlas.api.contracts.costs import CostReadParams, CostReadResult, ResearchUsage
from atlas.api.contracts.registry_balance import COST_READ
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.routines import Connection
from atlas.api.rpc_errors import RpcError
from atlas.store import allowances, computer_costs, research_charges, tasks
from atlas.store.lifecycles import ALLOWANCES


async def read(connection: Connection, params: CostReadParams) -> CostReadResult:
    if params.task_id and tasks.find(connection.database, params.task_id) is None:
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, "This task no longer exists.")
    computer = connection.accounts.cloud_computer
    usage = await computer.runtime_usage() if computer else None
    amounts = computer_costs.breakdown(connection.database, params.task_id)
    if params.task_id:
        pending = allowances.totals(connection.database, params.task_id)[1]
    else:
        pending = connection.database.execute(
            "SELECT COALESCE(SUM(amount),0) FROM call_allowances "
            f"WHERE status IN {ALLOWANCES.sql('unsettled')}"
        ).fetchone()[0]
    return CostReadResult(
        research_usage=[
            ResearchUsage.model_validate(row)
            for row in research_charges.summary(connection.database, params.task_id)
        ],
        model_billed_usd=amounts.get("model", 0) + amounts.get(allowances.IMAGE, 0),
        paid_tools_estimated_usd=amounts.get("paid_tool", 0),
        computer_estimated_usd=amounts.get("computer", 0),
        reserved_or_uncertain_usd=pending,
        infrastructure_uncertain=usage is None or usage.uncertain,
        pricing_configured=usage is not None and usage.pricing_configured,
        storage_month_estimated_usd=usage.storage_month_usd if usage else None,
        server_month_estimated_usd=usage.server_month_usd if usage else None,
    )


COST_ANSWERS = (answered_by(COST_READ, read),)
