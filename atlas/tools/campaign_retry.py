"""Retry only a confirmed failed CRM note; preserve failed and uncertain receipt history."""

import json

from atlas.store import campaigns
from atlas.store.db import transaction
from atlas.tool_names import current_name
from atlas.tools.campaign_execution import displayed, run
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error


async def retry(args: JsonObject, context: ToolContext) -> str:
    try:
        original = str(args.get("operation_id", ""))
        row = context.database.execute(
            "SELECT campaign_id,tool,arguments_json,requirements_json,status,purpose "
            "FROM campaign_operations WHERE id=?",
            (original,),
        ).fetchone()
        if row is None or current_name(row[1]) != "EditCrmRecord" or row[5] != "recordkeeping":
            raise ValueError("Only a retained failed campaign CRM note supports this retry.")
        child = context.database.execute(
            "SELECT o.id,o.status,o.result_json FROM campaign_logging_retries r "
            "JOIN campaign_operations o ON o.id=r.retry_operation_id "
            "WHERE r.failed_operation_id=?",
            (original,),
        ).fetchone()
        if child:
            return json.dumps(
                displayed(
                    {
                        "operation_id": child[0],
                        "status": child[1],
                        "result": json.loads(child[2]) if child[2] else None,
                        "reused": True,
                    },
                    context,
                )
            )
        if row[4] != "failed":
            raise ValueError(
                "Pending, unknown or completed logging cannot replay; reconcile its receipt."
            )
        saved = campaigns.find(context.database, row[0])
        if saved is None or context.task is None:
            raise ValueError(
                "The current campaign and an active requested retry task are required."
            )
        parameters: JsonObject = json.loads(row[2])
        connection_id = str(parameters.get("crm", ""))

        def reserve(operation_id: str) -> None:
            with transaction(context.database):
                context.database.execute(
                    "INSERT INTO campaign_logging_retries VALUES (?,?,?)",
                    (original, operation_id, context.clock().timestamp()),
                )

        result = await run(
            saved,
            "EditCrmRecord",
            parameters,
            tuple(json.loads(row[3])),
            connection_id,
            context,
            identity="retry-log:" + original,
            reserved=reserve,
            historical=True,
        )
        return json.dumps(result)
    except (ValueError, TypeError) as error:
        return tool_error(str(error))


register(
    "RetryCampaignCrmNote",
    {
        "description": "Retry an independently requested confirmed failed campaign CRM note once. "
        "Original and retry receipts remain retained. Unknown/pending work must reconcile "
        "without replay. Nothing here repeats sending or paid preparation. Not for a first note "
        "(CreateCampaignCrmNote). Returns the retry's operation id, status and result, or the "
        "earlier retry's when one was already made.",
        "parameters": {
            "type": "object",
            "properties": {
                "operation_id": {
                    "type": "string",
                    "description": "Required. The failed CRM note's operation id.",
                }
            },
            "required": ["operation_id"],
            "additionalProperties": False,
        },
    },
    retry,
    namespace="atlas",
    step=("record", "failed campaign record-keeping"),
    effects=Effects(scope_checked=True, acts=True, made_or_sent=True),
)
