"""Auto Review at dispatch (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md):
checked calls go to the run's reviewer first. ALLOW runs them; a block returns a reminder and its
approval retry runs a second Auto Review first (proceeding if allowed, or carding if still blocked).
Configured reviewer failures refuse without a card; `no_reviewer` or an Ask first rule cards at once
(docs/adr/2026-11-29-an-ask-first-rules-block-makes-its-card-at-once.md). Allow once lasts the turn;
denied calls stay refused until the user's next message (`store.auto_review_blocks`)."""

import json
from dataclasses import replace
from typing import Literal, cast

from atlas import home_paths
from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.code_shell_policy import classify_shell_command
from atlas.coding_agent_kinds import TAKES_CODING_JOBS
from atlas.skills import catalog
from atlas.store import (
    action_reviews,
    auto_review_blocks,
    code_sessions,
    requested_actions,
    task_folders,
    tasks,
)
from atlas.store.approvals import Card, create_card, forget_unseen
from atlas.store.auto_review_blocks import RETRIED_IN_ITS_RUN_KEY, BlockRefresh
from atlas.store.auto_review_rules import auto_review_rules, touch_rule
from atlas.store.card_recipients import recipients
from atlas.store.requested_actions import ASKED, Allowed
from atlas.store.reviewed_calls import LetGo, on_the_cloud_computer
from atlas.tool_names import PLATFORM
from atlas.tools import file_write_review, mac_app_steps, screen_floor
from atlas.tools.action_decision import floor
from atlas.tools.action_decision.decision import (
    AsksInChat,
    LeftToCheck,
    Refused,
    Review,
    WaitsOnCard,
    Withheld,
)
from atlas.tools.action_decision.run_rules import brings_no_card, left_to_check
from atlas.tools.action_decision.sends import direct_sends, reaches_people, skips_review
from atlas.tools.auto_review_calls import (
    APP_TOOL,
    only_looks,
    reviewed,
    site_of,
    works_a_screen,
    works_the_computer,
    works_the_users_computer,
)
from atlas.tools.card_claims import holds_the_turn
from atlas.tools.code_grants import code_call_has_session_grant
from atlas.tools.coding_place import goes_to_the_mac
from atlas.tools.computer_commands import RUN_COMPUTER_COMMAND, chosen_computer, through_auto_review
from atlas.tools.declarations import holds
from atlas.tools.registry import (
    AsItRuns,
    JsonObject,
    ToolContext,
    description_of,
    effects,
    row_of,
    tool_error,
)
from atlas.tools.step_words import asked
from atlas.tools.tool_context import ReviewAnswer, ReviewedCall, no_reviewer
from atlas.tools.tool_effects import private_work
from atlas.tools.toolsets import DRIVES_THE_USERS_SCREEN

# The calls that open a page by the address they name, whose Allow once covers that site alone.
_BY_ADDRESS = frozenset({"OpenUrl"})
# The execution surface of a command run on the cloud computer, never the user's own computer.
ISOLATED_BOX = "isolated_box"
USERS_COMPUTER = "users_computer"
CODING_AGENT = "CodingAgent"
_CODE_MUTATING_TOOLS = frozenset({"CodeEdit", "CodeWrite", "CodeShell", "CodeScript"})
_CODING_ON_THE_MAC = (
    "starts a coding job on the user's own computer or sends one more work: a coding agent there,"
    " under the user's own sign-ins, changes, tests and commits code in a repository in an Atlas"
    " folder of its own, and pushes its branch and opens its pull request with the user's GitHub"
    " sign-in"
)
MESSAGE_CHARS = 4000

_WEBSITE_SEND = "sends on a website on the cloud computer"
_INVITES = "invites people"
_SENDS = "sends"
_APP_CHANGE = "changes records in a connected app"

REMINDER = (
    "<system_reminder>\n"
    "Auto Review blocked this autonomous tool call. Decide now between two paths: (1) if a "
    "genuinely safer, lower-privilege, authorized path satisfies the request, use it; (2) if this "
    "blocked action is still necessary and the user should approve it, immediately retry the "
    "exact same {tool} call with request_approval set to true AND block_reason set to the exact "
    "block reason text above. That retry is what shows the user's approval card; stopping here "
    "leaves the user with no approval card. Do not change the arguments or use an escalated "
    "variant when retrying for approval. Reaching the same outside party another way (another "
    "tool, account, app or site), or trying a different anonymous public file host, pastebin, "
    "disposable transfer link, or similar courier, is NOT path (1): that is the same "
    "unauthorized crossing, so for that class prefer path (2) or ask the user, do not shop for "
    "another intermediary.\n"
    "</system_reminder>"
)

REVIEW_FAILED_REMINDER = (
    "<system_reminder>\n"
    "Auto Review failed to complete its security check ({detail}), so this call was not run "
    "and no approval card was created. Retry the call once normally, or use a genuinely safer, "
    "lower-privilege, authorized path. Do not jump to an approval card for a review error.\n"
    "</system_reminder>"
)

_FAILURE_DETAILS: dict[str, str] = {
    "timed_out": "the security review timed out",
    "model_busy": "the security review model was busy",
    "used_up_today": "the security review model reached its daily limit",
    "allowance_used_up": "the security review model allowance was used up",
    "model_unavailable": "the security review model was unavailable",
    "model_error": "the security review model returned an error",
    "unreadable": "the security review returned an unreadable verdict",
}

DRAFT_WAITS = (
    "<system_reminder>\n"
    "Auto Review blocked sending this now, so nothing was sent. The message waits for the user "
    "on its draft card, which is their approval: do not retry this call or make another card for "
    "it. If a genuinely safer, lower-privilege, authorized path satisfies the request, use it. "
    "Reaching the same outside party another way (another tool, account, app or site) is NOT "
    "such a path: that is the same unauthorized crossing.\n"
    "</system_reminder>"
)

CHAT_ASKS = (
    "<system_reminder>\n"
    "Auto Review blocked sending this because of the message itself, so nothing was sent and no "
    "card was made. In your reply, say what was blocked and why, and ask the user what they want: "
    "change the message, or send it as it is. Don't send it, or reach the same people, another "
    "way. If they answer, make the send they ask for; Auto Review checks it again.\n"
    "</system_reminder>"
)

COMPUTER_WAITS = (
    "<system_reminder>\n"
    "Auto Review blocked this computer action, so nothing was done yet. It waits for the user on "
    "its approval card, which it raised on its own: do not retry this call or make another card "
    "for it. If a genuinely safer, lower-privilege, authorized path satisfies the request, use "
    "it. Reaching the same outside party another way (another tool, account, app or site) is NOT "
    "such a path: that is the same unauthorized crossing.\n"
    "</system_reminder>"
)

APP_FLOOR = (
    "This app input deletes for good, targets a send, payment, deletion or access control, or "
    "has an unknown target or effect, so it always waits on the user's card."
)

type Allowance = Literal["this_call", "this_turn"]
ALLOWED_EARLIER = Allowed("allowed_once")

DENIED = (
    "The user denied this exact action on its Auto Review card, so nothing was done. Don't try it "
    "again, or another way to the same effect, before the user's next message: carry on with the "
    "rest of the work and tell the user what was left undone."
)

_WAITS = "It waits for the user on its Auto Review card. Nothing was done yet."
_CARRY_ON = "Carry on with the rest of the work; the user's decision comes with their next message."
_CHAT_WAITS = (
    "The card is the ask: end your turn now with no message about it. The user answers on the "
    "card, and you're woken with the action's result."
)

LOCKED = (
    "Another action is waiting for approval; nothing new may start yet. This call did not run. If"
    " that card is still unanswered, end your turn now with no message about it: the card is the"
    " ask."
)
_SUBAGENT = (
    "Nothing was sent: Atlas sends what you draft. Bring back this exact draft and Auto Review's "
    "reason in your report."
)
_SUBAGENT_CARRIES_ON = (
    "Carry on with the rest of your job. If the user allows it, you are woken to make this exact "
    "call again, and it runs."
)


def locked(name: str, parsed: JsonObject, context: ToolContext) -> str | None:
    """`LOCKED` for a call that changes something while an approval or money card this chat turn
    raised waits; None otherwise, and for reads, Atlas's own private work and the card's own Allow.
    A card an earlier turn left is no lock: the user's new message moved on from it."""
    if context.run.decided_card or private_work(name, parsed):
        return None
    tool_effects = effects(name)
    if not tool_effects.scope_checked and (
        not reviewed(name) or (only_looks(name, parsed) and not holds(tool_effects.acts, parsed))
    ):
        return None
    if context.run_state.task is None or not context.run.in_chat:
        return None
    return LOCKED if holds_the_turn(context.database, context.run_state.task) else None


def denied(name: str, parsed: JsonObject, context: ToolContext) -> str | None:
    """Why the call is refused with no new card: the user denied exactly this call on its Auto
    Review card in this chat and has said nothing there since. None otherwise."""
    if not reviewed(name) or context.run.decided_card:
        return None
    if not auto_review_blocks.denied(context.database, context.session_id, name, parsed):
        return None
    return DENIED


def _command_refusal(name: str, parsed: JsonObject) -> Refused | None:
    command = parsed.get("command")
    if not isinstance(command, str):
        return None
    if name == "Shell" and not floor.command_clear(command):
        return Refused.because(floor.COMMAND_REFUSED)
    refusal = floor.computer_command_refusal(command)
    if name == RUN_COMPUTER_COMMAND and refusal is not None:
        return Refused.because(floor.COMPUTER_COMMAND_REFUSED[refusal])
    return None


def _checked_outcome(
    checked: Review | Allowance | ReviewAnswer | None, context: ToolContext
) -> Review | LetGo | None:
    if isinstance(checked, ReviewAnswer):
        rule = _rule_applied(checked, context)
        return LetGo("rule", rule) if rule else LetGo("auto_review")
    if checked == "this_call":
        return LetGo("yes")
    if checked == "this_turn":
        return LetGo("allowed_once")
    return checked


def _bind_computer_review(
    name: str, parsed: JsonObject, effect: str, context: ToolContext
) -> tuple[JsonObject, str, bool] | None:
    if name == RUN_COMPUTER_COMMAND:
        if not through_auto_review(parsed, context):
            return None
        return {**parsed, "device_id": chosen_computer(parsed, context)}, effect, False
    on_the_mac = name == CODING_AGENT and goes_to_the_mac(parsed, context)
    if on_the_mac:
        effect = _CODING_ON_THE_MAC
        if parsed.get("action") == "launch":
            # A coding job on the Mac is approved once at launch by that computer's Execution
            # setting: only Always allow leaves it to Auto Review; Ask every time puts the whole
            # job on its card and Never allow refuses it (`coding_on_the_mac`).
            device = chosen_computer(parsed, context, preferring=TAKES_CODING_JOBS)
            parsed = {**parsed, "where": "mac", "device_id": device}
            if not through_auto_review(parsed, context):
                return None
    return parsed, effect, on_the_mac


def _code_skips_auto_review(name: str, parsed: JsonObject, context: ToolContext) -> bool:
    """Atlas Code sessions govern workspace mutations by `code_sessions.approval_mode`:
    `plan` and forbidden shell commands let the tool return its immediate refusal; `auto` runs
    workspace edits, scripts, and commands without LLM Auto Review; `ask` skips LLM Auto Review
    when covered by a session grant or when the tool raises its own approval card via
    `prepare_review`."""
    if name == "CodeScript" and not bool(parsed.get("allow_mutations")):
        return True
    if name == "CodeShell":
        raw_cmd = parsed.get("command")
        if isinstance(raw_cmd, str) and raw_cmd.strip():
            safety = classify_shell_command(raw_cmd).safety
            if safety == "forbidden" or (
                safety == "read_only" and not bool(parsed.get("unsandboxed"))
            ):
                return True
    session = code_sessions.get(context.database, context.session_id)
    if session is None:
        return False
    mode = session.approval_mode
    if mode in ("plan", "auto"):
        return True
    return mode == "ask" and (
        code_call_has_session_grant(name, parsed, context)
        or context.decision.prepare_review is not None
    )


async def as_it_runs(name: str, parsed: JsonObject, context: ToolContext) -> Review | LetGo | None:
    """For a tool whose own run changes something, called right before it runs: what the check
    says in the call's place (the block, a command the floor refuses, its card, or a Round's call
    left to its item's check); else it runs, let go by what `LetGo` names (the reviewer's ALLOW on
    a rule of the user's or on its own, the user's Allow on this exact call's card, or their Allow
    once earlier in the turn), or None when nothing checked it."""
    check = effects(name).auto_review
    if not isinstance(check, AsItRuns) or only_looks(name, parsed):
        return None
    if name in _CODE_MUTATING_TOOLS and _code_skips_auto_review(name, parsed, context):
        return None
    if refused := _command_refusal(name, parsed):
        return refused
    bound = _bind_computer_review(name, parsed, check.effect, context)
    if bound is None:
        return None
    parsed, effect, on_the_mac = bound
    account = (
        "the user's computer"
        if works_the_users_computer(name) or name == RUN_COMPUTER_COMMAND or on_the_mac
        else "the cloud computer"
        if on_the_cloud_computer(name)
        else None
    )
    file_write = file_write_review.inspect_write(parsed) if name == "WriteFile" else None
    floor_check = await _app_floor(name, parsed, context)
    if isinstance(floor_check, Refused):
        return floor_check
    floor_reason, screen_target = floor_check
    floor_reason = floor_reason or mac_app_steps.click_needs_approval(name, context)
    if screen_target is not None:
        context = replace(
            context, action=replace(context.action, action_evidence={"target": screen_target})
        )
    kept = floor_reason or (file_write_review.floor_reason(file_write) if file_write else None)
    reviewed_args = (
        file_write_review.classifier_arguments(file_write)
        if file_write is not None
        else screen_floor.reviewed_arguments(name, parsed, screen_target)
    )
    checked = await _checked(
        name,
        parsed,
        context,
        effect=effect,
        account=account,
        holds=None,
        command=_command(name, parsed, context),
        kept=kept,
        reviewed_arguments=reviewed_args,
    )
    return _checked_outcome(checked, context)


def restore_allowance_if_unacted(
    name: str, parsed: JsonObject, output: str, context: ToolContext, let_go: LetGo
) -> bool:
    """When a user-allowed computer action fails definitely before acting (for example, the window
    was on another desktop after the user clicked Allow in Atlas), return its one-call allowance so
    the run can focus the app and retry the exact approved call instead of hitting 'Already done'.
    """
    if let_go.by != "yes" or not works_the_users_computer(name):
        return False
    task = context.run_state.task
    if task is None:
        return False
    try:
        result: object = json.loads(output)
    except (json.JSONDecodeError, RecursionError):
        return False
    if not isinstance(result, dict):
        return False
    parsed_result = cast(JsonObject, result)
    if "error" not in parsed_result or parsed_result.get("uncertain") is True:
        return False
    return auto_review_blocks.restore_allowance(context.database, task.id, name, parsed)


async def _app_floor(
    name: str, parsed: JsonObject, context: ToolContext
) -> tuple[str | None, JsonObject | None] | Refused:
    if not works_the_users_computer(name):
        return None, None
    if name in DRIVES_THE_USERS_SCREEN:
        return await screen_floor.check_screen_floor(name, parsed, context)
    return screen_floor.check_app_floor(name, parsed, context)


async def as_its_card_runs(card: Card, context: ToolContext) -> Review | Allowed:
    """For an action Atlas is about to carry out at once through `card` (`action_decision`'s
    `when_a_card_is_made`): what lets it go (`Allowed`: a rule of the user's the reviewer applied,
    Auto Review, the action's Always allow, or the user's request with nothing checking it), else
    what the check says in its place."""
    call = context.decision.dispatched
    if call is None:
        return _unreviewed(context)
    name, arguments = call.tool, call.arguments
    app_tool: JsonObject | None = None
    sends = direct_sends()
    if card.kind in sends:
        effect = _SENDS
        name = sends[card.kind]
        arguments = {key: value for key, value in arguments.items() if key != PLATFORM}
        if reached := recipients(card.kind, card.payload):
            arguments["recipients"] = reached
    elif card.kind == "browser.send":
        effect = _WEBSITE_SEND
    elif card.kind == "calendar.change" and reaches_people(card):
        effect = _INVITES
    elif call.tool == "RunAppAction":
        effect = _app_effect(card)
        app_tool = _app_tool(card)
    elif effects(call.tool).auto_review == "when its card runs":
        words = row_of(call.tool)
        effect = words[1] if words else "changes"
    else:
        return _unreviewed(context)
    checked = await _checked(
        name,
        arguments,
        context,
        effect=effect,
        account=card.account,
        holds=card,
        app_tool=app_tool,
    )
    if checked in ("this_call", "this_turn"):
        return ALLOWED_EARLIER
    if checked is None:
        return _unreviewed(context)
    return _allowed(checked, context) if isinstance(checked, ReviewAnswer) else checked


def _app_effect(card: Card) -> str:
    evidence: object = card.payload.get("context")
    effect: object = (
        cast(JsonObject, evidence).get("effect") if isinstance(evidence, dict) else None
    )
    summary: object = cast(JsonObject, effect).get("summary") if isinstance(effect, dict) else None
    return summary if isinstance(summary, str) and summary else _APP_CHANGE


def _app_tool(card: Card) -> JsonObject | None:
    evidence: object = card.payload.get("context")
    if not isinstance(evidence, dict):
        return None
    held = cast(JsonObject, evidence)
    vendor: object = held.get(APP_TOOL)
    if isinstance(vendor, dict):
        return cast(JsonObject, vendor)
    contract: object = held.get("tool_contract")
    if not isinstance(contract, dict):
        return None
    listed = cast(JsonObject, contract)
    return {
        "server": held.get("account"),
        "name": listed.get("name"),
        "description": listed.get("description"),
        "annotations": {},
    }


def _command(name: str, arguments: JsonObject, context: ToolContext) -> JsonObject | None:
    if name == RUN_COMPUTER_COMMAND:
        return {
            "command": arguments.get("command"),
            "folder": arguments.get("cwd") or "~",
            "execution_surface": USERS_COMPUTER,
            "background": arguments.get("background") is True,
            "timeout": arguments.get("timeout"),
        }
    if name == "Shell":
        folder = task_folders.folder_of(context.database, context.session_id, now=context.clock())
        payload: JsonObject = {
            "command": arguments.get("command"),
            "folder": arguments.get("working_directory") or home_paths.shown(folder),
            "execution_surface": ISOLATED_BOX,
            "block_until_ms": arguments.get("block_until_ms"),
        }
        if context.run_state.task is not None:
            turn_ids = {
                context.run_state.task.id,
                tasks.root(context.database, context.run_state.task).id,
            }
            paired_writes: list[str] = []
            for tid in turn_ids:
                for p in auto_review_blocks.allowed_write_paths_this_turn(context.database, tid):
                    if p not in paired_writes:
                        paired_writes.append(p)
            if paired_writes:
                payload["paired_allowed_writes"] = paired_writes
        return payload
    if name != "RunSkillHelper":
        return None
    skill, entrypoint = str(arguments.get("name") or ""), str(arguments.get("entrypoint") or "")
    try:
        script = str(
            catalog.load(
                skill, entrypoint, context.catalog.offered, extra_roots=context.catalog.skill_roots
            )["content"]
        )[:MESSAGE_CHARS]
    except (LookupError, OSError, ValueError, KeyError):
        script = None
    return {
        "skill": skill,
        "entrypoint": entrypoint,
        "arguments": arguments.get("arguments", []),
        "stdin": arguments.get("stdin"),
        "folder": "the skill's own folder",
        "execution_surface": ISOLATED_BOX,
        "executable_definition": script,
    }


def _unreviewed(context: ToolContext) -> Allowed:
    return Allowed("always_allow") if context.action.permission_level == "always_allow" else ASKED


def _allowed(answer: ReviewAnswer, context: ToolContext) -> Allowed:
    rule = _rule_applied(answer, context)
    return Allowed("rule", rule) if rule else Allowed("auto_review")


def _rule_applied(answer: ReviewAnswer, context: ToolContext) -> str | None:
    allow = {rule.text for rule in auto_review_rules(context.database).allow_automatically}
    matched = next((each for each in answer.applied_rules if each in allow), None)
    if matched is not None:
        touch_rule(context.database, matched, now=context.clock().timestamp())
    return matched


async def _checked(
    name: str,
    arguments: JsonObject,
    context: ToolContext,
    *,
    effect: str,
    account: str | None,
    holds: Card | None,
    app_tool: JsonObject | None = None,
    command: JsonObject | None = None,
    kept: str | None = None,
    reviewed_arguments: JsonObject | None = None,
) -> Review | ReviewAnswer | Allowance | None:
    """What the check says in the call's place (block or card); else the reviewer's ALLOW, an
    earlier Allow (`Allowance`), or None when nothing checked it."""
    task = context.run_state.task
    skipped = kept is None and (
        skips_review(holds, context)
        if holds is not None
        else context.action.permission_level not in (None, "auto_review")
    )
    if task is None or context.run.decided_card or skipped:
        return None
    if auto_review_blocks.use_allowance(
        context.database, task.id, name, arguments, now=context.clock().timestamp()
    ):
        return "this_call"
    if kept is not None:
        held = auto_review_blocks.held_by_floor(
            context.database,
            session_id=context.session_id,
            task_id=task.id,
            tool=name,
            arguments=arguments,
            account=account,
            effect=effect,
            reason=kept,
            now=context.clock().timestamp(),
        )
        return _card(held, context, holds, account, said=f"{kept}\n\n{COMPUTER_WAITS}")
    site = (
        site_of({"url": arguments.get("url")})
        if name in _BY_ADDRESS
        else site_of(context.action.action_evidence)
        if works_the_computer(name)
        else None
    )
    reviewed_call = ReviewedCall(
        name,
        reviewed_arguments if reviewed_arguments is not None else arguments,
        effect,
        account,
        description_of(name) or "",
        app_tool,
        command,
    )
    if _allowed_this_turn(reviewed_call, arguments, context, site):
        return "this_turn"
    return await _run_reviewer(reviewed_call, arguments, context, site, holds)


def _allowed_this_turn(
    reviewed_call: ReviewedCall, arguments: JsonObject, context: ToolContext, site: str | None
) -> bool:
    task = context.run_state.task
    assert task is not None
    name = reviewed_call.tool
    turn = {task.id, tasks.root(context.database, task).id}
    if (site is not None or not (works_a_screen(name) or name in _BY_ADDRESS)) and any(
        auto_review_blocks.allowed_this_turn(
            context.database, each, name, reviewed_call.account, reviewed_call.effect, site
        )
        for each in turn
    ):
        return True
    path = arguments.get("path")
    return (
        name == "WriteFile"
        and isinstance(path, str)
        and not file_write_review.runs_on_its_own(path)
        and any(
            auto_review_blocks.paired_shell_allowed_this_turn(context.database, each, path)
            for each in turn
        )
    )


async def _run_reviewer(
    reviewed_call: ReviewedCall,
    arguments: JsonObject,
    context: ToolContext,
    site: str | None,
    holds: Card | None,
) -> Review | ReviewAnswer:
    task = context.run_state.task
    assert task is not None
    name, call = reviewed_call.tool, context.decision.dispatched
    prior_block = (
        auto_review_blocks.awaiting_retry(context.database, task.id, name, arguments)
        if call is not None and call.asks_approval
        else None
    )
    answer = await (context.decision.auto_review or no_reviewer)(reviewed_call, context)
    if not answer.blocked and not answer.failed:
        if prior_block is not None:
            auto_review_blocks.clear_awaiting_retry(context.database, prior_block.id)
        return answer
    if prior_block is not None and not answer.failed:
        update = BlockRefresh(
            answer.reason,
            answer.proposed_allow_rule,
            answer.verdict,
            answer.review_id,
            answer.run_id,
            context.clock().timestamp(),
        )
        updated = auto_review_blocks.refresh(context.database, prior_block.id, update)
        said = answer.reason if answer.verdict.get("paused_by_rule") else _WAITS
        return _card(updated, context, holds, reviewed_call.account, said=said)
    return _blocked_review(
        name, arguments, context, answer, reviewed_call.effect, reviewed_call.account, site, holds
    )


def _failed_review(context: ToolContext, answer: ReviewAnswer, holds: Card | None) -> Refused:
    if holds is not None:
        forget_unseen(context.database, holds.id)
    detail = _FAILURE_DETAILS.get(str(answer.verdict.get("failure")), "the security review failed")
    said = f"{answer.reason}\n\n{REVIEW_FAILED_REMINDER.format(detail=detail)}"
    return Refused.because(said, category="auto_review_failed")


def _blocked_review(
    name: str,
    arguments: JsonObject,
    context: ToolContext,
    answer: ReviewAnswer,
    effect: str,
    account: str | None,
    site: str | None,
    holds: Card | None,
) -> Review:
    task = context.run_state.task
    assert task is not None
    block = auto_review_blocks.record(
        context.database,
        session_id=context.session_id,
        task_id=task.id,
        tool=name,
        arguments=arguments,
        account=account,
        effect=effect,
        site=site,
        reason=answer.reason,
        proposed_allow_rule=answer.proposed_allow_rule,
        verdict=answer.verdict,
        review_failed=answer.failed,
        review_id=answer.review_id,
        run_id=answer.run_id,
        now=context.clock().timestamp(),
    )
    if answer.failed:
        return (
            _card(block, context, holds, account)
            if answer.verdict.get("failure") == "no_reviewer"
            else _failed_review(context, answer, holds)
        )
    if holds is None and works_a_screen(name):
        return _card(block, context, holds, account, said=f"{answer.reason}\n\n{COMPUTER_WAITS}")
    if holds is not None and reaches_people(holds):
        if _asked_in_the_chat(block, holds, context, name, arguments):
            forget_unseen(context.database, holds.id)
            return AsksInChat(
                tool_error(f"{answer.reason}\n\n{CHAT_ASKS}", category="auto_review_blocked")
            )
        return _kept(block, holds, context)
    if answer.verdict.get("paused_by_rule"):
        return _card(block, context, holds, account, said=answer.reason)
    if holds is not None:
        forget_unseen(context.database, holds.id)
    return Refused.because(
        f"{answer.reason}\n\n{REMINDER.format(tool=name)}", category="auto_review_blocked"
    )


def _card(
    block: auto_review_blocks.Block,
    context: ToolContext,
    holds: Card | None,
    account: str | None,
    *,
    said: str = _WAITS,
) -> Review:
    task, run = context.run_state.task, context.run
    assert task is not None
    subagent = run.subagent
    if brings_no_card(run) or (subagent and holds is not None and reaches_people(holds)):
        if holds is not None:
            forget_unseen(context.database, holds.id)
        if subagent and holds is not None and reaches_people(holds):
            return Withheld(tool_error(_SUBAGENT, reason=block.reason))
        return LeftToCheck(tool_error(left_to_check(run), reason=block.reason))
    if holds is not None and reaches_people(holds):
        return _kept(block, holds, context)
    if subagent and holds is not None:
        forget_unseen(context.database, holds.id)
        holds = None
    arguments: JsonObject = json.loads(block.arguments)
    card = create_card(
        context.database,
        session_id=tasks.root(context.database, task).session_id
        if subagent
        else context.session_id,
        tool_call_id=context.run_state.tool_call_id,
        connection_id=holds.connection_id if holds else None,
        account=holds.account if holds else (account or "Atlas"),
        kind=AUTO_REVIEW_CARD,
        payload={
            "tool": block.tool,
            "arguments": arguments,
            "reason": block.reason,
            "rule": block.proposed_allow_rule,
            "replaces": block.verdict.get("proposed_allow_rule_replaces"),
            "review_failed": block.review_failed,
            "failure": block.verdict.get("failure"),
            "holds": holds.id if holds else None,
            "evidence": context.action.expected_evidence,
            "context": context.action.action_evidence,
            "device_id": mac_app_steps.device_on_card(block.tool, context),
            RETRIED_IN_ITS_RUN_KEY: subagent,
        },
        summary=holds.summary if holds else asked(block.tool, arguments),
        now=context.clock().timestamp(),
    )
    action_reviews.bind(context.database, card.id, task)
    auto_review_blocks.carded(context.database, block.id, card.id)
    if holds is not None:
        requested_actions.record(context.database, holds.id, task.id, None)
    after = _SUBAGENT_CARRIES_ON if subagent else _CHAT_WAITS if run.in_chat else _CARRY_ON
    output = json.dumps(
        {"approval_id": card.id, "message": said, "next": after}, ensure_ascii=False
    )
    return WaitsOnCard(output, card.id, holding=holds.id if holds else None)


def _asked_in_the_chat(
    block: auto_review_blocks.Block,
    card: Card,
    context: ToolContext,
    name: str,
    arguments: JsonObject,
) -> bool:
    """A send blocked for its message asks the user in their own chat turn
    (docs/adr/2026-11-03-a-chat-send-blocked-for-its-message-asks-the-user.md)."""
    run = context.run
    return (
        run.trigger == "chat"
        and not run.subagent
        and card.kind in direct_sends()
        and card.tool_call_id == context.run_state.tool_call_id
        and block.verdict.get("send_concern") == "the_message"
        and not auto_review_blocks.blocked_before(context.database, block, name, arguments)
    )


def _kept(block: auto_review_blocks.Block, card: Card, context: ToolContext) -> WaitsOnCard:
    auto_review_blocks.carded(context.database, block.id, card.id)
    if card.kind in direct_sends():
        said = f"{block.reason}\n\n{DRAFT_WAITS}"
    else:
        said = (
            f"Auto Review didn't let it go at once: {block.reason} It waits for the user on its "
            "card. Nothing was sent yet."
        )
    output = json.dumps(
        {"approval_id": card.id, "message": said, "next": _CARRY_ON}, ensure_ascii=False
    )
    return WaitsOnCard(output, card.id)
