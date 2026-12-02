"""Read bounded value-free browser failure counters without replaying website input."""

import json

from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import browser_configured
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.cloud_computer_schemas import READ_PAGE_DIAGNOSTICS
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.untrusted import FROM_THE_WEB


async def browser_diagnostics(args: JsonObject, context: ToolContext) -> str:
    """Unavailable observation stays a limitation; counters do not establish website success."""
    try:
        result = await ask_cloud_computer(
            context, lambda computer, asker: computer.browser.diagnostics(asker)
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(
        {**result, "untrusted": FROM_THE_WEB, "message": "Read recent browser failure counters."},
        ensure_ascii=False,
    )


register(
    "ReadPageDiagnostics",
    READ_PAGE_DIAGNOSTICS,
    browser_diagnostics,
    check_fn=browser_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("read", "browser failures"),
    screen="browser",
)
