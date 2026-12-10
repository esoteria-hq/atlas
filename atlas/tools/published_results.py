"""Publish a requested cloud result without retaining transient model observations; a spreadsheet,
document or deck is also placed as a Drive file (`drive_files.place_published`)."""

import json
from dataclasses import asdict

from pydantic import BaseModel, Field

from atlas.integrations.cloud_computer import (
    CloudComputerError,
    cloud_computer_configured,
)
from atlas.published_results import publish_cloud_file, publish_pdf_copy
from atlas.store import document_checks, document_summaries, published_files, tasks
from atlas.tools.arguments import text
from atlas.tools.cloud_computer_asks import Stopped, computer_client, or_stop, task_asker
from atlas.tools.document_looks import checks_said
from atlas.tools.document_summaries import SUMMARY
from atlas.tools.drive_files import DRIVE_ACCOUNT, GOOGLE_FORMAT, SAVE_TO_DRIVE, place_published
from atlas.tools.folders import in_notepad
from atlas.tools.publish_checks import check_published
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    register,
    schema_from_model,
    tool_error,
)

_NOTEPAD_IS_PRIVATE = (
    "Notepad pages are Atlas's own notes and are never published: write what the user should have"
    " in a file on the cloud computer and publish that."
)


async def publish(args: JsonObject, context: ToolContext) -> str:
    path = text(args, "path")
    task = context.run_state.task
    computer = computer_client(context)
    if not path or task is None or computer is None:
        return tool_error("Choose a file from this task on the cloud computer.")
    if in_notepad(path):
        return tool_error(_NOTEPAD_IS_PRIVATE)

    def guard() -> None:
        if (context.run_state.stopped and context.run_state.stopped.is_set()) or not tasks.owned(
            context.database,
            task,
            now=context.clock().timestamp(),
        ):
            raise ValueError("This task no longer owns its execution.")

    try:
        guard()
        file = await or_stop(
            context,
            publish_cloud_file(
                context.database,
                computer,
                task,
                path,
                text(args, "expected_digest"),
                context.clock().timestamp(),
                guard,
            ),
        )
    except (ValueError, OSError, CloudComputerError, Stopped) as error:
        return tool_error(str(error) or "The user stopped this task.")
    document_summaries.keep(context.database, file.id, text(args, "summary"))
    if document_checks.read(context.database, file.id) is None:
        await publish_pdf_copy(
            context.database, computer, task, file, task_asker(context), context.clock().timestamp()
        )
    try:
        content = published_files.whole(context.database, file)
        checks = await check_published(context, file, content)
    except Stopped:
        return tool_error("The user stopped this task.")
    placed = await place_published(
        context,
        file,
        checks=checks,
        to_drive=args.get("save_to_drive") is True,
        account=text(args, "drive_account"),
        native=args.get("google_format") is True,
    )
    message = f"Published {file.name} for download." + checks_said(checks)
    return json.dumps(
        {
            "file": asdict(file),
            "retained": {"published_id": file.id, "expected_digest": file.digest},
            "lifetime": "Retained in this profile until this result or the profile is deleted.",
            **({"verification": checks.model_dump()} if checks is not None else {}),
            "message": message,
            **placed,
        }
    )


class PublishFileParams(BaseModel):
    path: str = Field(
        description="Required. The finished file's path in this task's folder or in ~.",
    )
    expected_digest: str | None = Field(
        default=None,
        description=(
            "The version to publish, when a result gave it; it "
            "is refused if the file changed since."
        ),
    )
    summary: str | None = Field(default=None, description=str(SUMMARY["description"]))
    save_to_drive: bool | None = Field(default=None, description=str(SAVE_TO_DRIVE["description"]))
    google_format: bool | None = Field(default=None, description=str(GOOGLE_FORMAT["description"]))
    drive_account: str | None = Field(default=None, description=str(DRIVE_ACCOUNT["description"]))


register(
    "PublishFile",
    schema_from_model(
        "Publish a finished task file as a retained downloadable result. "
        "Returns the file, its retained published_id and expected_digest for later authorized "
        "requests, and its checks; "
        "SearchPublishedFiles can find it by name, and CopyToCloudComputer reads that exact"
        " version. "
        "A path in ~ names the file as it is now, which later work may change; a /tmp path may "
        "end with the command. Never promise either as a retained handle. "
        "Downloads work while the cloud computer sleeps. Not for transient vision "
        "observations. In a chat, attach the file to a SendToUser message "
        "(where there is no SendToUser, write MEDIA:<path> on a line of its own where the user "
        "should see it). A web page opens in a sealed preview that "
        "can't load anything from the internet. Put everything it needs inside the file: "
        "scripts, styles, fonts, and pictures as data. It shows the numbers from when you made "
        "it and can't fetch new ones.",
        PublishFileParams,
    ),
    publish,
    check_fn=cloud_computer_configured,
    makes_file=True,
    namespace="atlas",
    step=("publish", "a file for you to download"),
    effects=Effects(acts=True, made_or_sent=True),
    hands_on=("path",),
)
