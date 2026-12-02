"""Bounded semantic browser views retain rich DOM references and saved output conventions."""

import json

from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.cloud_computer_schemas import LIST_PAGE_REGIONS, READ_PAGE_REGION, SHORT_CHARS
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.saved import kept
from atlas.tools.untrusted import FROM_THE_WEB


async def browser_regions(args: JsonObject, context: ToolContext) -> str:
    try:
        result = await ask_cloud_computer(
            context,
            lambda computer, asker: computer.browser.regions(asker, args.get("max_regions", 30)),
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(
        {**result, "untrusted": FROM_THE_WEB, "message": "Read the page's available regions."},
        ensure_ascii=False,
    )


async def browser_read_region(args: JsonObject, context: ToolContext) -> str:
    body = {
        key: args[key]
        for key in (
            "scope_id",
            "depth",
            "max_nodes",
            "max_chars",
            "interactive_only",
            "start",
            "revision",
        )
        if key in args
    }
    try:
        result = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.read_region(body, asker)
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    shown = kept(
        context,
        f"page region {result['scope_id']} {result['url']}",
        str(result["snapshot"]),
        SHORT_CHARS,
    )
    return json.dumps(
        {
            **result,
            "snapshot": shown.text,
            **shown.saved,
            "untrusted": FROM_THE_WEB,
            "message": "Read the selected page region.",
        },
        ensure_ascii=False,
    )


register(
    "ListPageRegions",
    LIST_PAGE_REGIONS,
    browser_regions,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("read", "page regions"),
    screen="browser",
)
register(
    "ReadPageRegion",
    READ_PAGE_REGION,
    browser_read_region,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("read", "a page region"),
    screen="browser",
)
