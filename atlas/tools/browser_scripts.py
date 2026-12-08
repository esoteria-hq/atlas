"""RunBrowserCode, a computerUse tool: one async Playwright function does a web task in one call on
the cloud computer and returns what it found or did
(docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md)."""

import json
from typing import Any

from atlas.integrations.cloud_computer_config import browser_configured, where_atlas_browses
from atlas.integrations.cloud_computer_types import Page
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.browser_results import page_tool
from atlas.tools.computer_cards import APP
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    ToolContext,
    register,
    tool_error,
)

MOST_CODE = 16_384

DESCRIPTION = (
    "Automate a web task in one call: pass one async Playwright function, "
    "`async (page) => { ...; return value; }`, that does the task and returns what it found or "
    "did. Use it for repetitive work on a page: several items take one call that loops over "
    "them and returns an array, such as `async (page) => { const done = []; for (const row of "
    "await page.getByRole('row').all()) { done.push(await row.innerText()); } return done; }`, "
    "or a loop that calls page.goto for each URL you read. Send one call at a time and put "
    "dependent steps in one script. The return value is JSON and comes back as `result`, with "
    "console output in `stdio`; return a short receipt such as `{ ok, url, summary }`. The page "
    "is the tab in front, the one browser_snapshot reads; start with page.goto(url, { waitUntil: "
    "'domcontentloaded' }) when you need a site. Each call starts fresh with only page and "
    "console in scope: no require, process, fetch, setTimeout, Blob or Buffer. There is no "
    "expect; check conditions in code and return what you found. A call may run 30 seconds and "
    "return 256 KB. Actions time out after 5 s unless you pass timeout; don't sleep with "
    "page.waitForTimeout, wait for the element, text or URL you expect. Read a list or table "
    "with one allInnerTexts() or innerText() on its container.\n\n"
    "Target what you have seen: click, fill and select through getByRole(role, { name, exact: "
    "true }) or getByLabel when the page showed that role, name or label, and otherwise through "
    "getByText(text, { exact: true }) scoped to its container. When a locator matches several "
    "elements, scope it to the container you saw instead of taking .first().\n\n"
    "A click, Enter or Space that would press a control that sends, posts, pays, buys, books or "
    "deletes is refused (policy_denied): stop the script before it and press that one with "
    "browser_click, so it goes through its card. Sign-in and payment fields stay with "
    "FillVaultLogin, the Secure Form or Take over.\n\n"
    "Blocked: in-page JavaScript (page.evaluate, evaluateHandle, $eval, $$eval, "
    "locator.evaluate, evaluateAll, waitForFunction, addScriptTag, setContent), element handles "
    "(page.$, page.$$), other tabs and contexts (page.context()), setViewportSize, routes, "
    "cookies and storage, direct HTTP requests, screenshots and PDFs (browser_vision, "
    "browser_save_pdf), file uploads (browser_upload), and URLs other than http, https and "
    "about:blank. Instead of in-page JavaScript: attributes with "
    "`for (const a of await page.locator('a').all()) out.push([await a.innerText(), await "
    "a.getAttribute('href')])`; a field's value with inputValue(); a click with click({ force: "
    "true }); scrolling with el.scrollIntoViewIfNeeded() or page.mouse.wheel(0, 2000).\n\n"
    "Failures come back as `error` with a `code`: policy_denied names the blocked call or the "
    "send it would press; do it another way. job_failed is an exception from your code, such as "
    "a TimeoutError from a missing element; fix the code. worker_failed is a browser fault; "
    "retry once. timed_out means the call ran past 30 seconds; split it. The steps before a "
    "failure already ran, so continue from the failed step instead of rerunning the script."
)

SCHEMA: JsonObject = {
    "description": DESCRIPTION,
    "parameters": {
        "type": "object",
        "properties": {
            "code": {
                "type": "string",
                "description": "A JavaScript function containing Playwright code to execute. It "
                "will be invoked with a single argument, page, which you can use for any page "
                "interaction. For example: `async (page) => { await page.getByRole('button', "
                "{ name: 'Next' }).click(); return await page.title(); }`",
            }
        },
        "required": ["code"],
    },
}


async def browser_run_code(args: JsonObject, context: ToolContext) -> str:
    code = args.get("code")
    if not isinstance(code, str) or not code.strip() or len(code) > MOST_CODE:
        return tool_error(f"Give code: one async Playwright function of at most {MOST_CODE} chars.")
    ran: dict[str, Any] = {}

    async def run(computer: Any, asker: Any) -> Page:
        page, answer = await computer.run_code(code, asker)
        ran.update(answer)
        return page

    shown = json.loads(await page_tool(context, "Ran a script on", run))
    if not ran:
        return json.dumps(shown, ensure_ascii=False)
    failure = ran.get("error")
    if failure and failure["code"] == "runtime_unavailable":
        return tool_error(_no_runtime(), code=failure["code"])
    shown["stdio"] = ran.get("stdio", [])
    if failure:
        shown["code"] = failure["code"]
        shown["error"] = f"{failure['code']}: {failure['message']}"
        return json.dumps(shown, ensure_ascii=False)
    shown["result"] = ran.get("result")
    return json.dumps(shown, ensure_ascii=False)


def _no_runtime() -> str:
    """Why no script ran, for the user and, in the sentence naming tools, for Atlas."""
    fix = (
        " Install Node.js 24 if this computer has none; running Atlas's installer again adds"
        " Playwright."
        if where_atlas_browses() == "atlas_chrome"
        else ""
    )
    return (
        f"Scripts can't run in Atlas's browser here: they need Node.js and Playwright.{fix}"
        " Do each step with ClickElement, TypeIntoElement and the other browser tools instead."
    )


register(
    "RunBrowserCode",
    SCHEMA,
    browser_run_code,
    check_fn=browser_configured,
    device="cloud computer",
    card=ActionCard(
        APP, "Run a script on {target.title|the page}", "Run", (Line("Script", "code"),)
    ),
    namespace="cloud-computer",
    step=("run", "a script on a page"),
    effects=Effects(
        scope_checked=True,
        review="mixed",
        auto_review=AsItRuns(
            "runs a Playwright script on a website on the cloud computer: clicks, "
            "typing and pages it opens"
        ),
    ),
    in_a_run=InARun(progress=True),
    screen="page input",
)
