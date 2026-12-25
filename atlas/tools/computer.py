"""The cloud computer's desktop outside the browser: `OpenCloudComputerApp` opens an app and
`Computer` looks at the screen or applies one input to it, with observations shown
only to the vision call."""

import json
from typing import Literal

from pydantic import BaseModel, Field

from atlas.integrations.cloud_computer import (
    CloudComputerError,
    NoAnswer,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_answers import BrowserSurface
from atlas.pictures import Picture
from atlas.tools import step_words
from atlas.tools.arguments import text
from atlas.tools.cloud_computer_asks import Stopped, ask_cloud_computer, or_stop
from atlas.tools.computer_cards import native_input
from atlas.tools.folders import plain
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    LookFailed,
    Step,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.untrusted import FROM_OTHERS


async def open_app(args: JsonObject, context: ToolContext) -> str:
    try:
        answer = await ask_cloud_computer(
            context,
            lambda computer, asker: computer.computer(
                "open",
                {
                    "app": args.get("app"),
                    "path": plain(path) if isinstance(path := args.get("path"), str) else path,
                },
                asker,
            ),
        )
    except (CloudComputerError, Stopped) as error:
        return _failure(error)
    return json.dumps({"status": answer["status"], "message": "Started the requested native app."})


async def observe(args: JsonObject, context: ToolContext) -> str:
    if context.services.look_at is None:
        return tool_error(
            "No vision model is connected to this task. Do not retry observing the screen; "
            "use non-visual tools or tell the user a vision model is needed."
        )
    try:
        answer = await ask_cloud_computer(
            context, lambda computer, asker: computer.computer("observe", {}, asker)
        )
        picture = answer.pop("jpeg_base64")
        looked = await or_stop(
            context,
            context.services.look_at(
                Picture("image/jpeg", picture),
                text(args, "question") or "Describe this app's content and actionable coordinates.",
            ),
        )
    except (CloudComputerError, LookFailed, Stopped) as error:
        return _failure(error)
    return json.dumps(
        {
            **answer,
            "description": looked,
            "untrusted": FROM_OTHERS,
            "message": "Observed this task's native app.",
        }
    )


async def action(args: JsonObject, context: ToolContext) -> str:
    if not text(args, "intent"):
        return tool_error("Say which requested change this action performs in intent.")
    body = {key: value for key, value in args.items() if key != "intent"}
    try:
        await ask_cloud_computer(
            context, lambda computer, asker: computer.computer("action", body, asker)
        )
    except (CloudComputerError, Stopped) as error:
        return _failure(error)
    return json.dumps({"message": "Applied the requested input. Observe and verify its outcome."})


def _failure(error: Exception) -> str:
    if isinstance(error, BrowserSurface):
        return tool_error(
            str(error),
            surface="browser",
            next_tools=["ReadPageElements", "LocatePageTarget", "DragPoint"],
            retry_native=False,
        )
    return tool_error(str(error), uncertain=isinstance(error, NoAnswer))


SCREENSHOT = "screenshot"


class OpenCloudComputerAppParams(BaseModel):
    app: Literal["terminal", "editor", "document", "spreadsheet", "files"] = Field(
        description="Which app to open. Required."
    )
    path: str | None = Field(
        default=None,
        description="The file or folder to open: ~/… or a path in this task's folder. "
        "Leave it out to open the app's default document or location.",
    )


class ComputerParams(BaseModel):
    action: Literal[
        "screenshot", "click", "double_click", "right_click", "drag", "type", "key", "scroll"
    ] = Field(
        description="What to do on the cloud computer's desktop: screenshot looks "
        "without touching anything; every other action applies one input. Required."
    )
    question: str | None = Field(
        default=None,
        description="For screenshot: what to find out about the screen. Leave it out "
        "to have the app's content and actionable coordinates described.",
    )
    observation_id: str | None = Field(
        default=None,
        description="The observation_id the latest screenshot returned. Required for "
        "every action but screenshot; it can be used once.",
    )
    intent: str | None = Field(
        default=None,
        description="Which requested change this input performs, in a few words. "
        "Required for every action but screenshot.",
    )
    x: int | None = Field(
        default=None,
        description="X pixel on the screen, from the screenshot's coordinates, for "
        "click, double_click, right_click and scroll, or the start point for drag.",
    )
    y: int | None = Field(
        default=None,
        description="Y pixel on the screen, from the screenshot's coordinates, for "
        "click, double_click, right_click and scroll, or the start point for drag.",
    )
    text: str | None = Field(default=None, description="Text to type. Required for type.")
    key: str | None = Field(
        default=None,
        description="Case-sensitive Linux key, e.g. ctrl+o, ctrl+s, ctrl+a, Return, "
        "Escape, Tab, alt+F4. Use lowercase ctrl, not CTRL. Required for key.",
    )
    direction: Literal["up", "down", "left", "right"] | None = Field(
        default=None,
        description="Scroll direction. Required for scroll.",
    )
    to_x: int | None = Field(
        default=None,
        description="X pixel of the drag's end point. Required for drag.",
    )
    to_y: int | None = Field(
        default=None,
        description="Y pixel of the drag's end point. Required for drag.",
    )


async def computer(args: JsonObject, context: ToolContext) -> str:
    """`Computer`: a look at the screen (`screenshot`), or one input on it."""
    if args.get("action") == SCREENSHOT:
        return await observe(args, context)
    return await action({key: value for key, value in args.items() if key != "question"}, context)


register(
    "OpenCloudComputerApp",
    schema_from_model(
        "Open a sandboxed editor, document, spreadsheet or file manager on the task's private "
        "Linux display. Document and spreadsheet open local LibreOffice, not Google Docs or "
        "Google Sheets. Not for Google Docs, Google Sheets or another web app: use its API "
        "or the browser. "
        "Use APIs and DOM browser controls for their "
        "supported tasks first. Editor/document/spreadsheet file paths are checked before "
        "the scope decision; missing files refuse without launching or creating a target. "
        "Opening an existing file displays it without editing or saving it; subsequent "
        "input is checked separately. Use WriteFile to create a file first, or omit the "
        "path to open the app's default document or location. Returns whether it started.",
        OpenCloudComputerAppParams,
    ),
    open_app,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("open", "an app on the cloud computer"),
    effects=Effects(scope_checked=True),
    in_a_run=InARun(progress=True),
    screen="desktop",
)


def _scrolls_or_looks(arguments: JsonObject) -> bool:
    return arguments.get("action") in {"scroll", "screenshot"}


register(
    "Computer",
    schema_from_model(
        "Control the cloud computer's desktop outside the browser (an app opened with "
        "OpenCloudComputerApp, a file dialog) by screenshot, click, double_click, "
        "right_click, drag, type, key and scroll. Start with screenshot: a separate vision "
        "call looks at the screen and answers question, with coordinates and a single-use "
        "observation_id good for thirty seconds; the picture never enters chat history. "
        "Every other action applies one requested input with that fresh observation_id, and "
        "a control or focus change rejects a stale one, so take a screenshot again after "
        "each input and verify its outcome. terminal runs on the same cloud computer: "
        "terminal for commands and files, Computer for the screen. Not for web pages: Chrome "
        "and web canvases use the browser tools (ReadPageElements, ClickElement, "
        "LocatePageTarget). Never type a sign-in yourself: stop and report it, so the user "
        "can do it on the screen. Returns the "
        "screen's description and its observation_id for screenshot, else that the input "
        "was applied.",
        ComputerParams,
    ),
    computer,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    card=native_input,
    namespace="cloud-computer",
    step=Step(("work", "on the cloud computer"), about=step_words.screenshot),
    effects=Effects(
        scope_checked=True,
        review="mixed",
        private_work=lambda args: args.get("action") == "screenshot",
        auto_review=AsItRuns("acts in an app on the cloud computer", only_looks=_scrolls_or_looks),
    ),
    in_a_run=InARun(progress=lambda args: args.get("action") != "screenshot"),
    screen="desktop",
)
