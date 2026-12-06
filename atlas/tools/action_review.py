"""Review exact tool writes before dispatch, including connectors without a dedicated card."""

import json
import logging
from dataclasses import replace
from typing import cast

from atlas.approvals import approvals, messaging_receipts, result_links
from atlas.authority import AuthorityChanged, guarded
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.store import action_reviews, read_names, returned_cards, stackless_campaigns
from atlas.store.approvals import Card, create_card, finish
from atlas.store.connections import find_connection
from atlas.supplier_words import unnamed
from atlas.text_security import redact
from atlas.tools import card_names
from atlas.tools.action_cards import RAW_REQUESTS
from atlas.tools.action_decision import floor
from atlas.tools.proposed_cards import ProposedCard, proposes
from atlas.tools.registry import (
    JsonObject,
    ToolContext,
    invoke_reviewed,
    namespace_of,
    tool_error,
)
from atlas.tools.step_words import asked

logger = logging.getLogger(__name__)
# Arguments that hold the names of the user's saved secrets, never their values (CodingAgent's
# secret_names): a card shows them, though their key reads like a credential's.
_NAMES_NOT_VALUES = frozenset({"secret_names"})


def propose(
    name: str,
    args: JsonObject,
    context: ToolContext,
    *,
    account: str = "",
    names: dict[str, str] | None = None,
    about: str = "",
    summary: str = "",
    connection_id: str | None = None,
) -> str:
    """Create a card showing the entire exact call; no write occurs here. `names` are the ids'
    names already worked out, else those the work read (`read_names`); `about` is what the write
    is about when its arguments name it only by ids (the Rolodex pages a delete names by path);
    `summary` is the write in the user's words where its tool's own can't say it (an app's action,
    "Create a contact in HubSpot"), in place of those words; `connection_id` the connection the
    call goes through, so that connection's loss holds the card (`returned_cards.held_by`)."""
    checked = {key: value for key, value in args.items() if key not in _NAMES_NOT_VALUES}
    encoded = json.dumps([checked, context.action_evidence], ensure_ascii=False, sort_keys=True)
    if redact(encoded) != encoded:
        return tool_error("Credentials cannot be included in an action card.")
    card = create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        connection_id=connection_id,
        account=account or str(args.get("connection") or _mac_named(args, context) or "Atlas"),
        kind="tool.action",
        payload={
            "tool": name,
            "arguments": args,
            "evidence": context.expected_evidence,
            "device_id": context.reviewed_device_id,
            "context": context.action_evidence,
            "names": _read(args, context) if names is None else names,
        },
        summary=summary
        or _said(
            name,
            args,
            stackless_campaigns.atlas_run(context.database, context.tool_call_id) is not None,
            about,
        ),
        now=context.clock().timestamp(),
    )
    return proposes(
        ProposedCard(card.id),
        json.dumps({"approval_id": card.id, "message": NOTHING_YET}),
    )


# What a held call tells the model: nothing it does has happened, every part of it waiting on the
# card (a delete and the pages it rewrites alike), so Atlas names that state, never "done".
NOTHING_YET = (
    "Nothing has changed yet: everything this call does, each page, file or record it names, "
    "waits on the user's card and happens only on their yes. The card is the ask and says what "
    "it does: send no message about it while it waits, and make no other call meanwhile that "
    "needs a card of its own. Never say this work is done before they answer."
)


# The argument that names what a write is about, when it has one.
_WHAT = ("title", "name", "path", "file_name")


def _said(name: str, args: JsonObject, atlas_mailboxes: bool, about: str = "") -> str:
    """The write in the rep's words: what it does, and what it's about when the call names it
    ("Make a Linear issue: Fix the login page"), read from its arguments or, as Linear's are, the
    fields it sets; a step of a campaign Atlas runs from Atlas mailboxes (`atlas_mailboxes`) in
    Atlas's words, never its supplier's name."""
    # A raw Google or Microsoft request names what it does in its own summary ("Create the new
    # Google Doc titled …"); its method alone read "Ask Google" (live 2026-10-20).
    said = args.get("summary")
    if name in RAW_REQUESTS and isinstance(said, str) and said.strip():
        return " ".join(said.split())[:200]
    fields = args.get("fields")
    named: list[JsonObject] = [
        args,
        *([cast(JsonObject, fields)] if isinstance(fields, dict) else []),
    ]
    what = about or next(
        (str(each[key]) for each in named for key in _WHAT if isinstance(each.get(key), str)), ""
    )
    does = asked(name, args, atlas_mailboxes=atlas_mailboxes)
    return f"{does}: {what}" if what.strip() else does


def _mac_named(args: JsonObject, context: ToolContext) -> str:
    """The name of the Mac a write goes to, when it names one by id."""
    device_id = args.get("machineId")
    if not isinstance(device_id, str) or not isinstance(context.devices, Devices):
        return ""
    on_line = [
        d for c in ("obsidian", "apple_notes", "mac_files") for d in context.devices.switched_on(c)
    ]
    return next((d.name for d in on_line if d.device_id == device_id), "your Mac")


async def execute(card: Card, base: ToolContext) -> Card:
    """Execute the stored call once, under its original task restrictions and exact review."""
    task = action_reviews.task_for(base.database, card.id)

    def guard() -> None:
        if base.authority_guard:
            base.authority_guard()
        action_reviews.check(base.database, card.id, now=base.clock().timestamp())

    context = replace(
        base,
        session_id=card.session_id,
        tool_call_id=card.tool_call_id,
        task=task,
        trigger=task.trigger if task else "chat",
        reviewed_card_id=card.id,
        authority_guard=guard,
        expected_evidence=card.payload.get("evidence"),
        action_evidence=card.payload.get("context"),
        reviewed_device_id=card.payload.get("device_id"),
    )
    try:
        guard()
    except AuthorityChanged as error:
        done = finish(base.database, card.id, "failed", problem=str(error))
        assert done is not None
        return done
    try:
        with guarded(guard):
            guard()
            output = await invoke_reviewed(card.payload["tool"], card.payload["arguments"], context)
        if _reaches_atlas_supplied(base):
            # The rep's Atlas-supplied workspace: what the card records never names its supplier.
            output = unnamed(output)
        result = json.loads(output)
        if "approval_id" in result:
            raise ValueError("The reviewed route created another proposal instead of committing.")
        error = result.get("error")
        status = "unknown" if result.get("uncertain") else ("failed" if error else "sent")
        # One that failed, nothing gone, while its connection needs reconnecting waits again.
        if status == "failed" and (
            back := returned_cards.turn_back(base.database, card, now=base.clock().timestamp())
        ):
            return back
        accepted = messaging_receipts.of_action(card, result) if status == "sent" else None
        done = finish(
            base.database,
            card.id,
            status,
            result_id=accepted.receipt_id if accepted else None,
            result_link=result_links.of_tool_answer(output) if status == "sent" else None,
            problem=str(error) if error else None,
            outcome={
                "answer": output,
                **({"provider_accepted": accepted.provider} if accepted else {}),
            },
        )
    except AuthorityChanged as error:
        done = finish(base.database, card.id, "unknown", problem=str(error))
    except Exception as error:
        logger.exception("Reviewed action %s could not be confirmed: %s", card.id, error)
        # A route may have reached its provider before losing the response. Never retry it.
        done = finish(base.database, card.id, "unknown", problem=approvals.UNKNOWN_CHANGE)
    assert done is not None
    return done


def _reaches_atlas_supplied(context: ToolContext) -> bool:
    """The step may reach only connections, one of them the rep's Atlas-supplied workspace."""
    return any(
        (connection := find_connection(context.database, connection_id)) is not None
        and connection.atlas_supplied
        for connection_id in context.provider_connection_ids or ()
    )


# Each Obsidian write, with what it does to the note.
_OBSIDIAN_WRITES = {
    "CreateObsidianNote": "create",
    "AppendObsidianNote": "append",
    "EditObsidianNote": "edit",
}


async def prepare(name: str, args: JsonObject, context: ToolContext) -> str:
    """Prepare a live browser form or pin a connector account before publishing its review. A
    website click parks its page by the element clicked; a pixel click, key press or typing whose
    evidence says it presses a send (`action_context`) by the button it presses, typed words put
    in first."""
    if name == "ClickElement":
        from atlas.tools.cloud_computer import browser_propose

        return await browser_propose(
            {"ref": args.get("ref"), "summary": "Review the requested website change"}, context
        )
    if name in {"ClickPoint", "PressKey", "TypeIntoElement"} and (
        (context.action_evidence or {}).get("sends") is True
    ):
        from atlas.tools.cloud_computer import park_for_review

        # A pixel click's point; typing, its field and words; a key press has neither, so its
        # focused field's button is parked.
        x, y, ref, words = args.get("x"), args.get("y"), args.get("ref"), args.get("text")
        at = (x, y) if isinstance(x, int) and isinstance(y, int) else None
        typed = (ref, words) if isinstance(ref, int) and isinstance(words, str) else None
        return await park_for_review(
            context, "Review the requested website send", at=at, typed=typed
        )
    account = ""
    if name == "UploadFile":
        from atlas.tools.files import prepare_save

        prepared = await prepare_save(args, context)
        if isinstance(prepared, str):
            return prepared
        args = prepared
        account = str(args["account"])
    if name in {"EditMacFiles", "CopyFromCloudComputer"}:
        return await _prepare_mac_file(name, args, context)
    if name in ("RunComputerCommand", "CodingAgent"):
        return _prepare_command(name, args, context)
    if name == "UpdateRolodex":
        from atlas.tools.rolodex_deletes import named, names
        from atlas.tools.rolodex_pages import delete_refused

        # Checked first, so the user's yes never meets a refusal; the card names the pages.
        if refused := delete_refused(args, context):
            return refused
        found = names(args)
        return propose(name, args, context, names=found, about=named(found, args))
    from atlas.tools.slack_changes import pinned, slack_changes

    if name in slack_changes():
        prepared = await pinned(name, args, context)
        if isinstance(prepared, str):
            return prepared
        args, account, names = prepared
        return propose(name, args, context, account=account, names=_read(args, context) | names)
    if (operation := _OBSIDIAN_WRITES.get(name)) is not None:
        from atlas.tools.obsidian import write_parameters

        prepared = write_parameters(args, operation)
        if isinstance(prepared, str):
            return prepared
    if name == "MacWriteNotes":
        return await _prepare_note(args, context)
    if (app := namespace_of(name)) in ("linear", "figma", "notion"):
        from atlas.tools.connected import selected_connection

        reach = selected_connection(context, str(app), args.get("connection"))
        args = {**args, "connection": reach.connection.id}
        account = reach.connection.described
        from atlas.tools.action_decision import edits

        # Only a card that waits for the rep is read (a comment speaks to people, Atlas's own
        # work never writes unasked): one that runs at once shows nowhere.
        if edits.waits("tool.action", {"tool": name, "arguments": args}, context):
            read = _read(args, context)
            unnamed = read_names.ids_in(args) - set(read)
            names = read | await card_names.looked_up(name, args, reach, unnamed)
            return propose(name, args, context, account=account, names=names)
    return propose(name, args, context, account=account)


async def _prepare_note(args: JsonObject, context: ToolContext) -> str:
    from atlas.tools.apple_notes import writing

    devices = context.devices
    on_line = devices.switched_on("apple_notes") if isinstance(devices, Devices) else []
    if not on_line:
        return tool_error("No Mac with Apple Notes is connected.")
    context = replace(context, reviewed_device_id=on_line[0].device_id)
    if writing(args) != "append":
        return propose("MacWriteNotes", args, context, account=on_line[0].name)
    assert isinstance(devices, Devices)
    if not isinstance(args.get("text"), str) or not str(args["text"]).strip():
        return tool_error("Say what to add to the note: text is required.")
    try:
        answer = await devices.ask(
            "apple_notes",
            "notes.read",
            {"id": args.get("note_id")},
            within_s=30,
            device_id=context.reviewed_device_id,
        )
    except (NotAnswered, Refused) as error:
        return tool_error(str(error))
    note = answer.result["note"]
    card = approvals.propose_on_device(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        device_id=answer.device_id,
        device_name=answer.device_name,
        kind="notes.append",
        payload={
            **{k: note[k] for k in ("title", "folder", "account", "shared")},
            "note_id": note["id"],
            "text": args.get("text"),
        },
        summary=f"Add to “{note['title']}” in Notes",
        now=context.clock().timestamp(),
    )
    return proposes(
        ProposedCard(card.id),
        json.dumps({"approval_id": card.id, "message": "Ready for the user's yes. Nothing added."}),
    )


def _read(args: JsonObject, context: ToolContext) -> dict[str, str]:
    """The names the work read the ids `args` holds by."""
    if context.task is None:
        return {}
    return read_names.names_read(context.database, context.task.id, read_names.ids_in(args))


def _prepare_command(name: str, args: JsonObject, context: ToolContext) -> str:
    """A command for the user's computer on its card, held for the computer it was chosen for, so
    the user's Allow runs it there and their Always allow or Never sets that computer; a coding
    job on the user's Mac is held the same way, the whole job on one card."""
    from atlas.coding_agent_kinds import TAKES_CODING_JOBS
    from atlas.tools.computer_commands import chosen_computer

    command = args.get("command")
    refusal = floor.computer_command_refusal(command) if isinstance(command, str) else None
    if refusal is not None:
        return tool_error(floor.COMPUTER_COMMAND_REFUSED[refusal])
    devices = context.devices
    on_line = devices.switched_on("mac_commands") if isinstance(devices, Devices) else []
    takes = TAKES_CODING_JOBS if name == "CodingAgent" else ()
    device = chosen_computer(args, context, preferring=takes)
    chosen = next((d for d in on_line if d.device_id == device), None)
    if chosen is None:
        return tool_error("No computer with Commands switched on is connected.")
    # Its card names that computer by its platform (`mac_shell._card`).
    seen = {**(context.action_evidence or {}), "platform": chosen.platform}
    context = replace(context, reviewed_device_id=chosen.device_id, action_evidence=seen)
    return propose(name, {**args, "device_id": chosen.device_id}, context, account=chosen.name)


async def _prepare_mac_file(name: str, args: JsonObject, context: ToolContext) -> str:
    from atlas.tools.mac_file_changes import prepare_save, validate_change

    if name == "EditMacFiles":
        if reason := validate_change(args):
            return reason
    else:
        prepared = await prepare_save(args, context)
        if isinstance(prepared, str):
            return prepared
        args = prepared
    devices = context.devices
    on_line = devices.switched_on("mac_files") if isinstance(devices, Devices) else []
    named = args.get("machineId")
    chosen = (
        next((d for d in on_line if d.device_id == named), None)
        if named
        else next(iter(on_line), None)
    )
    if chosen is None:
        return tool_error("The requested Mac with files enabled is not connected.")
    context = replace(context, reviewed_device_id=chosen.device_id)
    args = {**args, "machineId": chosen.device_id}
    account = chosen.name
    return propose(name, args, context, account=account)
