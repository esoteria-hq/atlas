"""Retrieve checked website links or current documents and guide known transfer failures."""

import json

from atlas.integrations.cloud_computer import cloud_computer_configured
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import text
from atlas.tools.browser_results import page_tool
from atlas.tools.cloud_computer_schemas import FETCH_PAGE_FILE
from atlas.tools.registry import Effects, InARun, JsonObject, ToolContext, register, tool_error


async def browser_fetch_file(args: JsonObject, context: ToolContext) -> str:
    ref, limit = args.get("ref"), args.get("max_bytes", 50_000_000)
    if (
        (ref is not None and (type(ref) is not int or ref < 1))
        or type(limit) is not int
        or not 1 <= limit <= 50_000_000
    ):
        return tool_error("Use a numbered link or omit ref, and max_bytes from 1 to 50,000,000.")
    if not text(args, "intent"):
        return tool_error("Say which requested file this retrieval obtains in intent.")
    result = json.loads(
        await page_tool(
            context,
            "Observed the file retrieval outcome on",
            lambda computer, asker: computer.browser.fetch_resource(
                ref, limit, asker, name=args.get("name")
            ),
        )
    )
    statuses = result.get("download_status", [])
    if (
        statuses
        and all(row["state"] == "failed" for row in statuses)
        and not result.get("download_updates")
    ):
        result["download_recovery"] = {
            "action": "inspect_download_control",
            "guidance": (
                "No transfer completed. This guarded retrieval refuses redirects and cannot "
                "replace every site's native download. Inspect the actual Download/Export "
                "control in a fresh ReadPageElements or ReadPageRegion; a Raw/View link "
                "may only navigate. Hover an unlabeled toolbar control, or use LocatePageTarget "
                "and browser pixel tools when text cannot identify it. Do not keep retrying "
                "this transfer route or reuse references from older saved observations. "
                "Verify the downloaded bytes before publishing."
            ),
        }
    return json.dumps(result, ensure_ascii=False)


register(
    "FetchPageFile",
    FETCH_PAGE_FILE,
    browser_fetch_file,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    card=ActionCard(
        "Cloud computer",
        "Retrieve {target.name|a requested file}",
        "Retrieve",
        (Line("File", "target.name"), Line("Resource", "target.resource")),
        ("ref", "max_bytes", "name"),
    ),
    namespace="cloud-computer",
    step=("save", "a website file"),
    effects=Effects(scope_checked=True, review="mixed"),
    in_a_run=InARun(progress=True),
    screen="page input",
)
