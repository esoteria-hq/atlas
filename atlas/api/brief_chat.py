"""Route chat brief requests into the same durable generation and document delivery path. A
request for a brief that already stands (today's morning brief, a meeting's own:
`brief_request.standing`) hands that one back, and only `refresh` writes it again, once the one
being written is done (live
2026-10-22 "how is my day lined up today?" wrote a second morning brief beside the 6 am one). A
write-up of a meeting Atlas didn't record is refused saying where the chat writes it from instead:
the user's own record of it (Granola or Gong notes, a Meet or Teams transcript)."""

import asyncio
import json
import time
from typing import Protocol

from pydantic import ValidationError

from atlas.api import brief_request
from atlas.api.brief_execution import NotRecorded
from atlas.api.contracts.briefs import BriefParams
from atlas.api.routines import RoutineAccounts
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.providers import Providers
from atlas.store import briefs, tasks
from atlas.store.lifecycles import TASKS
from atlas.tools.registry import JsonObject, ToolContext, tool_error

# The brief tools that reach this route through their run's routine control.
CONTROLS = frozenset({"GenerateBrief", "ReadBrief"})
# What a chat does instead when Atlas has no recording of the meeting to write up.
NOT_RECORDED = (
    "Write it up here in the chat from the user's own record of the meeting, as the "
    "meeting-write-up skill's Records Atlas didn't make says: Granola or Gong notes when "
    "connected, a Meet or Teams transcript, an emailed recap."
)


class BriefAccounts(RoutineAccounts, Protocol):
    @property
    def providers(self) -> Providers: ...


async def invoke(
    agent: Agent, accounts: BriefAccounts, name: str, args: JsonObject, context: ToolContext
) -> str:
    if context.trigger != "chat" or context.task is None or context.task.parent_id:
        return tool_error("Request briefs in the user's chat.")
    run = None
    mine = False
    try:
        briefs.publish(context.database)
        using = Using(context.database, accounts.providers, accounts.clock)
        given = args.get("meeting_id")
        if isinstance(given, str) and given:
            args = {**args, "meeting_id": await brief_request.meeting_of(using, given)}
        if name == "ReadBrief":
            identity = args.get("document_id")
            if isinstance(identity, str):
                doc = briefs.get(context.database, identity)
                if doc and doc["body"]:
                    return json.dumps(doc)
                # Still being written is no failure (live 2026-10-22 the step read "Failed").
                task = tasks.find(context.database, doc["task_id"]) if doc else None
                if doc and task and brief_request.stands(doc["body"], task):
                    return json.dumps(
                        {
                            "document_id": identity,
                            "status": "running",
                            "message": "Atlas is still preparing this brief; it will arrive in "
                            "Documents.",
                        }
                    )
                return tool_error("This document is not ready or unavailable.")
            docs = briefs.documents(context.database, args.get("meeting_id"))
            return json.dumps(
                {
                    "documents": [
                        {k: v for k, v in d.items() if k != "body"}
                        for d in docs
                        if not args.get("kind") or d["kind"] == args["kind"]
                    ][:20]
                }
            )
        params = BriefParams.model_validate({k: v for k, v in args.items() if k != "refresh"})
        if args.get("refresh") is True:
            found = await brief_request.going(using, params)
        else:
            found = await brief_request.standing(using, params)
        # A brief that already stood, or was still being written (which a refresh joins), is no
        # one's to stop from here: stopping this chat leaves it.
        mine = found is None
        run = found or await brief_request.generate(agent, using, params)
        until = time.monotonic() + 60  # real clock: a time limit on waiting for the brief
        while time.monotonic() < until:  # real clock: a time limit on waiting for the brief
            if context.stopped and context.stopped.is_set():
                if mine:
                    tasks.stop(context.database, run.task_id, now=accounts.clock().timestamp())
                    agent.stop_descendants(run.task_id)
                return tool_error("Brief generation was stopped.")
            task = tasks.find(context.database, run.task_id)
            if task is None:
                return tool_error("This brief task is no longer available.")
            if task.status not in TASKS.group("going"):
                briefs.publish(context.database)
                doc = briefs.get(context.database, run.document_id)
                return json.dumps(
                    {
                        **run.model_dump(),
                        "status": task.status,
                        "body": doc["body"] if doc and task.status == "completed" else "",
                        "problem": task.result if task.status != "completed" else None,
                    }
                )
            await asyncio.sleep(0.05)  # noqa: TID251 - polls a state that nothing signals
        return json.dumps(
            {
                **run.model_dump(),
                "status": "running",
                "message": "Atlas is still preparing the brief; it will arrive in Documents.",
            }
        )
    except asyncio.CancelledError:
        if run and mine:
            tasks.stop(context.database, run.task_id, now=accounts.clock().timestamp())
            agent.stop_descendants(run.task_id)
        raise
    except NotRecorded as error:
        return tool_error(f"{error} {NOT_RECORDED}")
    except (ValueError, OSError, ValidationError) as error:
        return tool_error(str(error))
