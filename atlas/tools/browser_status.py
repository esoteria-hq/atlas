"""Read task transfer receipts without repeating an export or claiming fresh execution."""

import json
from dataclasses import asdict

from atlas.integrations.cloud_computer import CloudComputerError, cloud_computer_configured
from atlas.integrations.cloud_computer_types import download_status_from
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.registry import (
    EmptyParams,
    InARun,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.untrusted import FROM_THE_WEB


async def browser_downloads(args: JsonObject, context: ToolContext) -> str:
    """Retain progression/uncertainty distinctions; metadata never certifies file contents."""
    try:
        answer = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.downloads(asker)
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(
        {
            "downloads": [asdict(row) for row in download_status_from(answer.get("downloads"))],
            "omitted": answer.get("omitted", 0),
            "untrusted": FROM_THE_WEB,
            "note": "Status only; no export repeated. Progressing files are incomplete; "
            "unknown outcomes must be inspected before retrying. Verify completed file contents.",
        }
    )


register(
    "ListDownloads",
    schema_from_model(
        "Read retained downloads, progress and failed/unknown "
        "outcomes for this task. Use after an export times out or the page stays unchanged; do not "
        "repeat its click. Not for fetching a file (FetchPageFile): it only reads status and "
        "never starts another transfer. Returns each download with its name, state "
        "(progressing, completed, failed or unknown), bytes received and the file once kept.",
        EmptyParams,
    ),
    browser_downloads,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("read", "download progress"),
    in_a_run=InARun(honest_waiting=True),
    screen="browser",
)
