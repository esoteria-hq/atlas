"""`BoxStatus`: read-only cloud computer readiness check without launching Chrome or Shell."""

import json
from dataclasses import dataclass
from typing import Literal

from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    cloud_computer_configured,
)
from atlas.tools import cloud_computer_schemas as schemas
from atlas.tools.cloud_computer_asks import (
    NO_CLOUD_COMPUTER,
    STOPPED,
    Stopped,
    computer_client,
    or_stop,
)
from atlas.tools.registry import (
    COUNTED_AS_A_REPORT,
    ONLY_READS,
    JsonObject,
    ToolContext,
    register,
    tool_error,
)

_BOX_STATUS_REMINDER = (
    "This check is for you, not the user. Leave restore details and this check out of what you "
    "tell them. If the computer is still starting up and they are waiting on it, tell them once "
    "that it is still starting up and offer what you can do without it."
)

type BoxReadiness = Literal["ready", "restoring", "starting", "unavailable", "unknown"]


@dataclass(frozen=True)
class BoxStatusReport:
    """Read-only readiness check result for the cloud computer."""

    status: BoxReadiness
    ready: bool
    lifecycle: str | None = None
    detail: str = ""


_LIFECYCLE_READINESS: dict[str, tuple[BoxReadiness, bool]] = {
    "ready": ("ready", True),
    "recovering": ("restoring", False),
    "starting": ("starting", False),
    "updating": ("starting", False),
    "sleeping": ("starting", False),
    "unavailable": ("unavailable", False),
    "out_of_hours": ("unavailable", False),
}


async def _broker_readiness(context: ToolContext, computer: CloudComputer) -> BoxStatusReport:
    await or_stop(context, computer.wake_recovery.status(context.session_id))
    update = computer.updates.told(context.session_id)
    if update is None:
        return BoxStatusReport(
            status="unknown", ready=False, detail="Readiness could not be determined."
        )
    lifecycle = update.lifecycle
    status, ready = _LIFECYCLE_READINESS.get(lifecycle, ("unknown", False))
    detail = update.reason or (
        "The cloud computer is asleep and will start when used." if lifecycle == "sleeping" else ""
    )
    return BoxStatusReport(status=status, ready=ready, lifecycle=lifecycle, detail=detail)


async def _direct_readiness(context: ToolContext, computer: CloudComputer) -> BoxStatusReport:
    try:
        response = await or_stop(context, computer.wake_recovery.read_awake("/storage"))
    except CloudComputerError as error:
        detail = str(error)
        if "asleep" in detail.lower():
            return BoxStatusReport(
                status="starting", ready=False, lifecycle="sleeping", detail=detail
            )
        return BoxStatusReport(status="unavailable", ready=False, detail=detail)
    if response.status_code == 200:
        return BoxStatusReport(status="ready", ready=True, lifecycle="ready")
    if response.status_code in (502, 503):
        return BoxStatusReport(
            status="starting", ready=False, detail="The cloud computer is still starting up."
        )
    return BoxStatusReport(
        status="unknown",
        ready=False,
        detail=f"Readiness check returned HTTP {response.status_code}.",
    )


async def box_status(_args: JsonObject, context: ToolContext) -> str:
    """Check the cloud computer's readiness without launching Chrome or running shell commands."""
    computer = computer_client(context)
    if computer is None:
        report = BoxStatusReport(status="unavailable", ready=False, detail=NO_CLOUD_COMPUTER)
    else:
        probe = _broker_readiness if computer.wake_recovery.enabled else _direct_readiness
        try:
            report = await probe(context, computer)
        except Stopped:
            return tool_error(STOPPED)
    result: JsonObject = {
        "status": report.status,
        "ready": report.ready,
        "message": f"Cloud computer status: {report.status}.",
    }
    if report.lifecycle:
        result["lifecycle"] = report.lifecycle
    if report.detail:
        result["detail"] = report.detail
    if not report.ready:
        result["note"] = _BOX_STATUS_REMINDER
    return json.dumps(result, ensure_ascii=False)


register(
    "BoxStatus",
    schemas.BOX_STATUS,
    box_status,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("check", "whether the cloud computer is ready"),
    effects=ONLY_READS,
    in_a_run=COUNTED_AS_A_REPORT,
    from_others=False,
)
