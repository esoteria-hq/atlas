"""The publish step's Drive file (`place_published`), the one place both ways Atlas makes a file
reach: the document tools and `PublishFile`. A file Atlas makes stays in Atlas, shown on its
file card for the user to open or download, unless the user asked for it in their drive in words
or in the routine's own instructions (`SAVE_TO_DRIVE`): then a spreadsheet, document or deck whose
checks passed goes into the Atlas folder of the user's first connected drive that lets Atlas save
there (or the one the request names, `DRIVE_ACCOUNT`), without a card (a requested edit in a
private folder); a new version within the same work of a file already there goes into that Drive
file, unless the user removed it from their drive or shared it since, or the drive can't refuse a
save once the file changed (a Drive file of its own then), and never over an edit the user made
since (it stays a chat file, the result pointing to making the change in that file). The result
names the Drive file (with its id, for a later change made in it) and its account for the answer,
and anything converting it lost; or why it couldn't be placed, kept with the file, which stays a
chat file, and for a connection that needs reconnecting a Connect card that holds nothing up
(docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md)."""

import json
import sqlite3

from atlas.connections.drive_placing import NotPlaced, chosen, office_kind, place
from atlas.document_models import Verification
from atlas.store import (
    action_reviews,
    connect_cards,
    connections,
    drive_files,
    execution_cards,
    published_files,
    tasks,
)
from atlas.store.drive_files import DriveFile, DriveProblem
from atlas.store.published_files import PublishedFile
from atlas.tools.action_review import propose
from atlas.tools.card_claims import now_a_card
from atlas.tools.connected import reachable_from
from atlas.tools.drive_follow_ups import Looked, described, edited_in_place, still_there
from atlas.tools.files import prepare_save
from atlas.tools.proposed_cards import capture_proposal
from atlas.tools.registry import JsonObject, ToolContext

# The tool parameter that puts a spreadsheet, document or deck in the user's drive.
SAVE_TO_DRIVE: JsonObject = {
    "type": "boolean",
    "description": (
        "True only when the user asked for this file in their Google Drive or OneDrive, in words"
        " in this conversation or in the routine's own instructions. Otherwise leave it out: the"
        " file stays in Atlas, where the user opens it from its file card or downloads it."
    ),
}
# What a result says of a file that stays in Atlas.
STAYS = (
    "It stays in Atlas: the user opens it from its file card, and Download saves it to their Mac."
    " It is not in their drive; save_to_drive puts it there only when they ask for that."
)
# The tool parameter that names the drive a spreadsheet, document or deck goes to.
GOOGLE_FORMAT: JsonObject = {
    "type": "boolean",
    "description": (
        "With save_to_drive, in Google Drive: true only when the user asked for a Google Sheet,"
        ' Doc or Slides file ("make it a Google Sheet"). Otherwise leave it out: the Excel,'
        " Word or PowerPoint file goes into their drive as it is."
    ),
}
DRIVE_ACCOUNT: JsonObject = {
    "type": "string",
    "description": (
        "For a spreadsheet, document or deck: the drive it goes to when the user names one, by"
        " its account or as they call it (OneDrive, Google Drive)."
    ),
}


async def place_published(
    context: ToolContext,
    file: PublishedFile,
    *,
    checks: Verification | None = None,
    to_drive: bool = False,
    account: str | None = None,
    looked: Looked | None = None,
    native: bool = False,
) -> JsonObject:
    """What the publish step's result says of `file`'s Drive file: `drive_file` (provider,
    account, app, link) and `drive_message` once it is placed in the first connected drive that
    lets Atlas save there (the one `account` names, when it names one), and `drive_lost`, what
    converting it lost, when it lost anything. Placed only `to_drive`, or as a new version of a
    file already in the drive; else `drive_message` says it stays in Atlas. Nothing when it isn't
    a spreadsheet, document or deck or one of its `checks` failed; in work Atlas started itself,
    the save card that asks first: it stays a chat file. One that can't be placed stays a chat
    file too, its Drive problem kept with it and given as `drive_problem` with `drive_message`; a
    connection that needs reconnecting brings, in a chat, a Connect card (`connect_card`), once a
    session, and the work carries on. A Drive file this call already `looked` for isn't looked for
    again."""
    task = context.task
    if office_kind(file.name) is None or unfinished_checks(checks) or task is None:
        return {}
    database = context.database
    version_of = _version_of(database, file)
    if not to_drive and version_of is None:
        return {"drive_message": STAYS}
    if not asked(context, task):
        return await _save_card(context, task, file, account)
    if (already := drive_files.find(database, file.id)) is not None:
        return named(already, problem=drive_files.problem(database, file.id))
    try:
        earlier = await still_there(context, version_of, looked)
        reach, version_of = chosen(reachable_from(context, "files"), account, earlier)
        content = published_files.whole(database, file)
        placed = await place(
            reach,
            database,
            file,
            content,
            version_of=version_of,
            pages=checks.pages if checks else 0,
            native=native,
        )
    except (ValueError, OSError) as error:
        return _not_placed(context, file, NotPlaced("refused", f"Atlas couldn't read it: {error}"))
    except NotPlaced as error:
        return _not_placed(context, file, error)
    said = named(placed.drive_file, placed.lost, problem=placed.problem)
    if placed.left is not None:
        said["drive_message"] += _LEFT[placed.left.why].format(app=placed.left.drive_file.app)
    return said


# Why an earlier version's Drive file was left as it was, for the model.
_LEFT = {
    "shared": (
        " The {app} file the earlier version went into is shared with others now, so Atlas didn't"
        " change it for everyone who sees it: this version is a separate file only the user sees."
        " Say so once."
    ),
    "unguarded": (
        " Google Drive can't refuse a save once the file changed, so Atlas never writes a new"
        " version over the {app} file the earlier version went into, which the user may be"
        " editing: this version is a separate file beside it. Say so once."
    ),
}


def _not_placed(context: ToolContext, file: PublishedFile, error: NotPlaced) -> JsonObject:
    drive_files.note_problem(context.database, file.id, error.problem, context.clock().timestamp())
    said: JsonObject = {
        "drive_problem": error.problem,
        "drive_message": (
            f"Atlas couldn't put {file.name} in the user's drive: {error} It stays a chat file,"
            " with preview, Download and Save to Drive."
        ),
    }
    if error.changed is not None:
        said["drive_message"] += (
            " Say so once." + edited_in_place(error.changed) + " Make this change that way,"
            " from the file as it is now."
        )
        return said
    if error.problem != "needs_reconnect" or not error.connector:
        said["drive_message"] += " Say so once."
        return said
    card = _connect_card(context, file, error.connector)
    if card is None:
        said["drive_message"] += " Say so once, with the way to reconnect it."
    else:
        name = connections.PROVIDER_NAMES.get(error.connector, error.connector)
        said["card"] = now_a_card(f"Reconnecting {name}", card)
        said["connect_card"] = card
        said["drive_message"] += (
            " A Connect card asks the user to reconnect it: say so once, and carry on."
        )
    return said


def _connect_card(context: ToolContext, file: PublishedFile, connector: str) -> str | None:
    """The Connect card a chat shows for reconnecting `connector`, asked once a session: None
    outside a chat, or when one already waits there."""
    if context.trigger != "chat":
        return None
    database = context.database
    if any(
        card.connector == connector and card.state == "waiting"
        for card in connect_cards.of_session(database, context.session_id)
    ):
        return None
    return connect_cards.ask(
        database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        connector=connector,
        why=f"to put {file.name} in your drive",
        now=context.clock().timestamp(),
    ).id


def named(
    placed: DriveFile, lost: tuple[str, ...] = (), *, problem: DriveProblem | None = None
) -> JsonObject:
    """What a tool result says of the Drive file `placed`: `drive_file` and `drive_message`
    naming where it is for the answer, with the `problem` it was placed despite and what
    converting it `lost`."""
    where = "Google Drive" if placed.provider == "google" else "OneDrive"
    place = (
        f"at the top of {placed.account}'s {where}, where only the user sees it: the Atlas"
        " folder is shared with others, and Atlas puts nothing where they see it unasked. Say so"
        " once, and why."
        if problem == "folder_shared"
        else f"in the Atlas folder of {placed.account}'s {where}. Say so once."
    )
    named: JsonObject = {
        "drive_file": described(placed),
        "drive_message": (
            f"It's a file the user opens in {placed.app} ({placed.link}), {place}"
            + edited_in_place(placed)
        ),
    }
    if problem is not None:
        named["drive_problem"] = problem
    if lost:
        named["drive_lost"] = list(lost)
        named["drive_message"] += (
            f" Converting it to a {placed.app} file lost what drive_lost names: tell the user"
            " once what didn't come through. The file Atlas made is unchanged."
        )
    return named


def _version_of(database: sqlite3.Connection, file: PublishedFile) -> DriveFile | None:
    """The Drive file of the file `file` is a new version of: one its task published before
    under the same name."""
    for version in published_files.earlier_versions(database, file):
        if (found := drive_files.find(database, version.id)) is not None:
            return found
    return None


def unfinished_checks(checks: Verification | None) -> bool:
    """Whether a made file's `checks` keep it out of the drive: any failed or couldn't run, so
    the file isn't finished."""
    return checks is not None and checks.outcome != "passed"


def asked(context: ToolContext, task: tasks.Task) -> bool:
    """Whether the rep's request covers placing a Drive file, or replacing one's content: any
    work but Atlas's own. A document tool's new file never runs under review (`private_work`
    skips the scope check), nor does `PublishFile`, which makes no card."""
    root = tasks.root(context.database, task)
    return not execution_cards.atlas_initiated(context.database, root.id)


async def _save_card(
    context: ToolContext, task: tasks.Task, file: PublishedFile, account: str | None
) -> JsonObject:
    """The save card ("Save {name} to your drive") that asks the rep first, its approval placing
    the file (`UploadFile`); none in a Subagent's or a round's work, which bring no card
    of their own, where the file stays a chat file."""
    if task.parent_id is not None or task.trigger == "round":
        return {
            "drive_message": (
                "It stays a chat file: in this work Atlas puts nothing in the user's drive without"
                " their yes, and no card asks for it here."
            )
        }
    try:
        reach, _ = chosen(reachable_from(context, "files"), account, None)
    except NotPlaced as error:
        return _not_placed(context, file, error)
    prepared = await prepare_save(
        {"from": {"published_id": file.id}, "account": reach.account}, context
    )
    if isinstance(prepared, str):
        return {"drive_message": f"Atlas couldn't ask to put it in the drive: {prepared}"}
    # Pinned to the drive chosen, though another provider's account has the same address.
    prepared["connection"] = reach.connection.id
    # The save card is this file's, never the proposal of the call that made the file.
    with capture_proposal() as save_card:
        said = propose("UploadFile", prepared, context, account=reach.account)
    if save_card.proposal is None:
        return {"drive_message": f"Atlas couldn't ask to put it in the drive: {json.loads(said)}"}
    action_reviews.bind(context.database, save_card.proposal.card_id, task)
    return {
        "drive_card": save_card.proposal.card_id,
        "drive_message": (
            "It stays a chat file until the user approves the card that puts it in"
            f" {reach.account}'s drive."
        ),
    }
