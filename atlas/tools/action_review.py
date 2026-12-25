"""Review exact tool writes before dispatch, including connectors without a dedicated card."""

import json
import logging
from dataclasses import replace
from typing import cast

from atlas import files_computer
from atlas.approvals import approvals, messaging_receipts, result_links
from atlas.authority import AuthorityChanged, guarded
from atlas.devices.devices import NotAnswered, Refused
from atlas.store import action_reviews, devices, read_names, returned_cards
from atlas.store.approvals import Card, create_card, finish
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
    """Create a card showing the entire exact call; no write occurs here."""
    checked = {key: value for key, value in args.items() if key not in _NAMES_NOT_VALUES}
    encoded = json.dumps(
        [checked, context.action.action_evidence], ensure_ascii=False, sort_keys=True
    )
    if redact(encoded) != encoded:
        return tool_error("Credentials cannot be included in an action card.")
    card = create_card(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        connection_id=connection_id,
        account=account or str(args.get("connection") or _mac_named(args, context) or "Atlas"),
        kind="tool.action",
        payload={
            "tool": name,
            "arguments": args,
            "evidence": context.action.expected_evidence,
            "device_id": context.action.reviewed_device_id,
            "context": context.action.action_evidence,
            "names": _read(args, context) if names is None else names,
        },
        summary=summary or _said(name, args, about),
        now=context.clock().timestamp(),
    )
    return proposes(
        ProposedCard(card.id),
        json.dumps({"approval_id": card.id, "message": NOTHING_YET}),
    )


NOTHING_YET = (
    "Nothing has changed yet: everything this call does, each page, file or record it names, "
    "waits on the user's card and happens only on their yes. The card is the ask and says what "
    "it does: send no message about it while it waits, and make no other call meanwhile that "
    "needs a card of its own. Never say this work is done before they answer."
)


_WHAT = ("title", "name", "path", "file_name")


def _said(name: str, args: JsonObject, about: str = "") -> str:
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
    does = asked(name, args)
    return f"{does}: {what}" if what.strip() else does


def _mac_named(args: JsonObject, context: ToolContext) -> str:
    device_id = args.get("machineId")
    if not isinstance(device_id, str) or context.services.devices is None:
        return ""
    on_line = [
        d
        for c in ("obsidian", "apple_notes", "mac_files")
        for d in context.services.devices.switched_on(c)
    ]
    return next(
        (d.name for d in on_line if d.device_id == device_id), f"your {files_computer.word()}"
    )


def _mac_click_refusal(card: Card, base: ToolContext, result: JsonObject) -> bool:
    """Preserve a typed permission failure without turning device prose into UI advice."""
    device_id = card.payload.get("device_id")
    return (
        card.tool_call_id.startswith("named_control_")
        and card.payload.get("tool") == "ClickInComputerApp"
        and result.get("code") == "accessibility_denied"
        and isinstance(result.get("error"), str)
        and isinstance(device_id, str)
        and devices.platform_of(base.database, device_id) == "macos"
    )


async def execute(card: Card, base: ToolContext) -> Card:
    """Execute the stored call once, under its original task restrictions and exact review."""
    task = action_reviews.task_for(base.database, card.id)

    def guard() -> None:
        if base.decision.authority_guard:
            base.decision.authority_guard()
        action_reviews.check(base.database, card.id, now=base.clock().timestamp())

    context = replace(
        base,
        session_id=card.session_id,
        run_state=replace(
            base.run_state,
            tool_call_id=card.tool_call_id,
            task=task,
            trigger=task.trigger if task else "chat",
        ),
        decision=replace(base.decision, authority_guard=guard),
        action=replace(
            base.action,
            reviewed_card_id=card.id,
            expected_evidence=card.payload.get("evidence"),
            action_evidence=card.payload.get("context"),
            reviewed_device_id=card.payload.get("device_id"),
        ),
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
        result = json.loads(output)
        if "approval_id" in result:
            raise ValueError("The reviewed route created another proposal instead of committing.")
        error = result.get("error")
        status = "unknown" if result.get("uncertain") else ("failed" if error else "sent")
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
                **(
                    {"mac_accessibility_denied": True}
                    if status == "failed" and _mac_click_refusal(card, base, result)
                    else {}
                ),
                **({"provider_accepted": accepted.provider} if accepted else {}),
            },
        )
    except AuthorityChanged as error:
        done = finish(base.database, card.id, "unknown", problem=str(error))
    except Exception as error:
        logger.exception("Reviewed action %s could not be confirmed: %s", card.id, error)
        done = finish(base.database, card.id, "unknown", problem=approvals.UNKNOWN_CHANGE)
    assert done is not None
    return done


_OBSIDIAN_WRITES = {
    "CreateObsidianNote": "create",
    "AppendObsidianNote": "append",
    "EditObsidianNote": "edit",
}


async def prepare(name: str, args: JsonObject, context: ToolContext) -> str:
    """Prepare a live browser form or pin a connector account before publishing its review."""
    if name == "ClickElement":
        from atlas.tools.cloud_computer import browser_propose

        return await browser_propose(
            {"ref": args.get("ref"), "summary": "Review the requested website change"}, context
        )
    if name in {"ClickPoint", "PressKey", "TypeIntoElement"} and (
        (context.action.action_evidence or {}).get("sends") is True
    ):
        from atlas.tools.cloud_computer import park_for_review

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
    if name in {"EditComputerFiles", "CopyFromCloudComputer", "WriteFile", "EditFile"}:
        return await _prepare_mac_file(name, args, context)
    if name in ("RunComputerCommand", "CodingAgent"):
        return _prepare_command(name, args, context)
    if name == "UpdateRolodex":
        from atlas.tools.rolodex_deletes import named, names
        from atlas.tools.rolodex_pages import delete_refused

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

        if edits.waits("tool.action", {"tool": name, "arguments": args}, context):
            read = _read(args, context)
            unnamed = read_names.ids_in(args) - set(read)
            names = read | await card_names.looked_up(name, args, reach, unnamed)
            return propose(name, args, context, account=account, names=names)
    return propose(name, args, context, account=account)


async def _prepare_note(args: JsonObject, context: ToolContext) -> str:
    from atlas.tools.apple_notes import writing

    devices = context.services.devices
    on_line = devices.switched_on("apple_notes") if devices is not None else ()
    if not on_line:
        return tool_error(
            "No Mac with Apple Notes is connected. Do not retry; ask the user to connect the "
            "user's Mac with Apple Notes switched on in Connectors, or proceed without Notes."
        )
    context = replace(
        context, action=replace(context.action, reviewed_device_id=on_line[0].device_id)
    )
    if writing(args) != "append":
        return propose("MacWriteNotes", args, context, account=on_line[0].name)
    assert devices is not None
    if not isinstance(args.get("text"), str) or not str(args["text"]).strip():
        return tool_error("Say what to add to the note: text is required.")
    try:
        answer = await devices.ask(
            "apple_notes",
            "notes.read",
            {"id": args.get("note_id")},
            within_s=30,
            device_id=context.action.reviewed_device_id,
        )
    except (NotAnswered, Refused) as error:
        return tool_error(str(error))
    note = answer.result["note"]
    card = approvals.propose_on_device(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.run_state.tool_call_id,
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
    if context.run_state.task is None:
        return {}
    return read_names.names_read(
        context.database, context.run_state.task.id, read_names.ids_in(args)
    )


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
    devices = context.services.devices
    on_line = devices.switched_on("mac_commands") if devices is not None else ()
    takes = TAKES_CODING_JOBS if name == "CodingAgent" else ()
    device = chosen_computer(args, context, preferring=takes)
    chosen = next((d for d in on_line if d.device_id == device), None)
    if chosen is None:
        return tool_error(
            "No computer with Commands switched on is connected. Do not retry; ask the user to "
            "switch on Commands on the user's computer in Connectors, or use the cloud computer "
            "instead."
        )
    seen = {**(context.action.action_evidence or {}), "platform": chosen.platform}
    context = replace(
        context,
        action=replace(context.action, reviewed_device_id=chosen.device_id, action_evidence=seen),
    )
    return propose(name, {**args, "device_id": chosen.device_id}, context, account=chosen.name)


async def _prepare_mac_file(name: str, args: JsonObject, context: ToolContext) -> str:
    from atlas.tools.mac_file_changes import prepare_save, validate_change

    if name == "EditComputerFiles":
        if reason := validate_change(args):
            return reason
    elif name == "CopyFromCloudComputer":
        prepared = await prepare_save(args, context)
        if isinstance(prepared, str):
            return prepared
        args = prepared
    devices = context.services.devices
    on_line = devices.switched_on("mac_files") if devices is not None else ()
    if name == "CopyFromCloudComputer":
        on_line = [d for d in on_line if d.platform == "macos"]
    named = args.get("machineId")
    if isinstance(named, str) and named.strip():
        chosen = next((d for d in on_line if d.device_id == named), None)
        if chosen is None and devices is not None:
            called = devices.called(named, "mac_files")
            if called is not None and called in on_line:
                chosen = called
    else:
        chosen = next((d for d in on_line if d.platform == "macos"), None) or next(
            iter(on_line), None
        )
    if chosen is None:
        return tool_error(
            f"The requested {files_computer.word()} with files enabled is not connected."
        )
    context = replace(context, action=replace(context.action, reviewed_device_id=chosen.device_id))
    args = {**args, "machineId": chosen.device_id}
    account = chosen.name
    return propose(name, args, context, account=account)
