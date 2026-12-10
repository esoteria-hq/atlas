"""Dispatch, and the harness's one door into tools; handlers return a JSON string."""

import inspect
import json
import logging
import sqlite3
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace

from atlas import config
from atlas.browser_state import OnTheScreen as OnTheScreen
from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.connection_problems import capture_problems
from atlas.connector_action_words import Drafts as Drafts
from atlas.connector_action_words import Row as Row
from atlas.model_providers import PromptSize
from atlas.skills.catalog import one_look as one_look
from atlas.source_refs import capture_sources, current_sources
from atlas.store import devices as stored_devices
from atlas.store import open_item_runs, rolodex_held, sales_quotes
from atlas.store.run_kind import RunKind as RunKind
from atlas.text_security import redact
from atlas.tool_names import USERS_MAC, current_name, current_names, current_tool_call
from atlas.tools import attachment_claims
from atlas.tools.action_decision.decision import Held, RunsNow, WaitsOnCard
from atlas.tools.action_decision.scope import within_scope as within_scope
from atlas.tools.acts import acts as acts
from atlas.tools.added_fields import card_words_of, offered_parameters, retry_of
from atlas.tools.added_fields import without_quiet as without_quiet
from atlas.tools.audio_parts import compact_if_large as compact_if_large
from atlas.tools.audio_parts import transcribe_audio as transcribe_audio
from atlas.tools.auto_review_calls import works_a_screen as works_a_screen
from atlas.tools.card_arrival import arrived
from atlas.tools.card_arrival import of_call as arrival_of
from atlas.tools.card_claims import holds_the_turn as holds_the_turn
from atlas.tools.card_claims import waits_on_its_card as waits_on_its_card
from atlas.tools.card_headings import give_heading
from atlas.tools.catalog_hints import ATLAS_TOOLS_FIRST as ATLAS_TOOLS_FIRST
from atlas.tools.catalog_hints import CATALOG_HINTS as CATALOG_HINTS
from atlas.tools.coding_job_mentions import job_words_refused as job_words_refused
from atlas.tools.coding_job_mentions import jobs_worked_on as jobs_worked_on
from atlas.tools.computer_away import without_the_users_computer
from atlas.tools.declarations import COUNTED_AS_A_REPORT as COUNTED_AS_A_REPORT

# What a tool declares where it registers, for the tools and the harness.
from atlas.tools.declarations import NAMESPACES as NAMESPACES
from atlas.tools.declarations import ONLY_READS as ONLY_READS
from atlas.tools.declarations import Account as Account
from atlas.tools.declarations import AsItRuns as AsItRuns
from atlas.tools.declarations import CheckFn as CheckFn
from atlas.tools.declarations import Declaration as Declaration
from atlas.tools.declarations import Effects as Effects
from atlas.tools.declarations import FinishedCall as FinishedCall
from atlas.tools.declarations import Handler as Handler
from atlas.tools.declarations import InARun as InARun
from atlas.tools.declarations import JsonObject as JsonObject
from atlas.tools.declarations import Namespace as Namespace
from atlas.tools.declarations import Needs as Needs
from atlas.tools.declarations import OnTheMac as OnTheMac
from atlas.tools.declarations import Step as Step
from atlas.tools.declarations import WaitsOnFor as WaitsOnFor
from atlas.tools.declarations import Words as Words
from atlas.tools.declarations import WordsFor as WordsFor
from atlas.tools.declarations import action_card as action_card
from atlas.tools.declarations import declaration as declaration
from atlas.tools.declarations import declared_now as declared_now
from atlas.tools.declarations import description_of as description_of
from atlas.tools.declarations import device_of as device_of
from atlas.tools.declarations import drafts_of as drafts_of
from atlas.tools.declarations import effects as effects
from atlas.tools.declarations import from_others as from_others
from atlas.tools.declarations import in_a_run as in_a_run
from atlas.tools.declarations import makes_file as makes_file
from atlas.tools.declarations import namespace_of as namespace_of
from atlas.tools.declarations import needs_of as needs_of
from atlas.tools.declarations import on_the_cloud_computer as on_the_cloud_computer
from atlas.tools.declarations import register as register
from atlas.tools.declarations import registered_names as registered_names
from atlas.tools.declarations import row_of as row_of
from atlas.tools.declarations import schema_of as schema_of
from atlas.tools.declarations import spends_credits as spends_credits
from atlas.tools.declarations import status_kind as status_kind
from atlas.tools.declarations import target_of as target_of
from atlas.tools.declarations import tool_configured as tool_configured
from atlas.tools.declarations import tools_where as tools_where
from atlas.tools.declarations import unregister as unregister
from atlas.tools.declarations import waits_on as waits_on
from atlas.tools.instruction_parts import RETRIEVED_PER_TURN as RETRIEVED_PER_TURN
from atlas.tools.instruction_parts import SKILL_AUTHORING_FIRST as SKILL_AUTHORING_FIRST
from atlas.tools.instruction_parts import agent_skills_block as agent_skills_block
from atlas.tools.instruction_parts import capability_line as capability_line
from atlas.tools.instruction_parts import chat_load_first as chat_load_first
from atlas.tools.instruction_parts import relevant_skills_note as relevant_skills_note
from atlas.tools.instruction_parts import skill_catalog_prompt as skill_catalog_prompt
from atlas.tools.instruction_parts import skill_context_prompt as skill_context_prompt
from atlas.tools.instruction_parts import skill_list_changes as skill_list_changes
from atlas.tools.proposed_cards import Proposal, capture_proposal
from atlas.tools.research_and_lookups import ATLAS_LOOKUPS as ATLAS_LOOKUPS
from atlas.tools.run_counts import keeps_records as keeps_records
from atlas.tools.run_counts import makes_progress as makes_progress
from atlas.tools.sent_message import SentFile as SentFile
from atlas.tools.sent_message import SentMessage as SentMessage
from atlas.tools.sent_message import as_sent as as_sent
from atlas.tools.sent_message import ends_turn as ends_turn
from atlas.tools.sent_message import read_sent as read_sent
from atlas.tools.sent_message import with_cards as with_cards
from atlas.tools.services import CloudComputerAccess as CloudComputerAccess
from atlas.tools.services import DeviceLine as DeviceLine
from atlas.tools.services import Lookups as Lookups
from atlas.tools.services import ProviderAccess as ProviderAccess
from atlas.tools.services import Transcriber as Transcriber
from atlas.tools.services import WebSearch as WebSearch
from atlas.tools.skill_guides import connected_connectors as connected_connectors
from atlas.tools.status_line import STATUS_PHRASES as STATUS_PHRASES
from atlas.tools.status_line import StatusKind as StatusKind
from atlas.tools.status_line import read_status as read_status

# What a tool call may use of its run, for the tools and the harness.
from atlas.tools.subagent_types import AUDIO_TYPES as AUDIO_TYPES
from atlas.tools.subagent_types import BACKGROUND_TYPES as BACKGROUND_TYPES
from atlas.tools.subagent_types import MEDIA as MEDIA
from atlas.tools.subagent_types import OFFERED_TYPES as OFFERED_TYPES
from atlas.tools.subagent_types import ONLY_IN_CHAT as ONLY_IN_CHAT
from atlas.tools.subagent_types import SUBAGENT_TYPES as SUBAGENT_TYPES
from atlas.tools.subagent_types import VIDEO_TYPES as VIDEO_TYPES
from atlas.tools.subagent_types import BackgroundType as BackgroundType
from atlas.tools.subagent_types import Manifest, manifests, readonly_manifest
from atlas.tools.subagent_types import SubagentType as SubagentType
from atlas.tools.subagent_types import offered_in as offered_in
from atlas.tools.tool_context import REVIEW_FAILED as REVIEW_FAILED
from atlas.tools.tool_context import ActionContext as ActionContext
from atlas.tools.tool_context import ActionInspector as ActionInspector
from atlas.tools.tool_context import ActionReviewer as ActionReviewer
from atlas.tools.tool_context import Authorizer as Authorizer
from atlas.tools.tool_context import AutoReviewer as AutoReviewer
from atlas.tools.tool_context import CardDesk as CardDesk
from atlas.tools.tool_context import CatalogContext as CatalogContext
from atlas.tools.tool_context import DecisionContext as DecisionContext
from atlas.tools.tool_context import Delegator as Delegator
from atlas.tools.tool_context import DispatchedCall as DispatchedCall
from atlas.tools.tool_context import Look as Look
from atlas.tools.tool_context import LookFailed as LookFailed
from atlas.tools.tool_context import LookUnavailable as LookUnavailable
from atlas.tools.tool_context import MemoryWrites as MemoryWrites
from atlas.tools.tool_context import ReviewAnswer as ReviewAnswer
from atlas.tools.tool_context import ReviewedCall as ReviewedCall
from atlas.tools.tool_context import ReviewFailure as ReviewFailure
from atlas.tools.tool_context import RunContext as RunContext
from atlas.tools.tool_context import ServiceContext as ServiceContext
from atlas.tools.tool_context import StepWaiting as StepWaiting
from atlas.tools.tool_context import Targeted as Targeted
from atlas.tools.tool_context import ToolContext as ToolContext
from atlas.tools.tool_context import review_failed as review_failed
from atlas.tools.tool_effects import changes_something
from atlas.tools.tool_effects import only_reads as only_reads
from atlas.tools.tool_effects import parallel_safe as parallel_safe
from atlas.tools.tool_outcome import ToolOutcome as ToolOutcome
from atlas.tools.tool_outcome import already as already
from atlas.tools.tool_outcome import invalid_arguments as invalid_arguments
from atlas.tools.tool_outcome import outcome_of
from atlas.tools.tool_outcome import parse_arguments as parse_arguments
from atlas.tools.tool_outcome import tool_error as tool_error
from atlas.tools.toolsets import ASK_USER_QUESTION as ASK_USER_QUESTION
from atlas.tools.toolsets import BROWSER_ASK_USER as BROWSER_ASK_USER
from atlas.tools.toolsets import CALL_DYNAMIC_TOOL as CALL_DYNAMIC_TOOL
from atlas.tools.toolsets import CODING_AGENT as CODING_AGENT
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER as DRIVES_THE_USERS_COMPUTER
from atlas.tools.toolsets import GET_DYNAMIC_TOOLS as GET_DYNAMIC_TOOLS
from atlas.tools.toolsets import REACT_TO_MESSAGE as REACT_TO_MESSAGE
from atlas.tools.toolsets import ROLODEX_READS as ROLODEX_READS
from atlas.tools.toolsets import SAVES_SKILLS as SAVES_SKILLS
from atlas.tools.toolsets import SEND_TO_USER as SEND_TO_USER
from atlas.tools.toolsets import SENT_UNFINISHED as SENT_UNFINISHED
from atlas.tools.toolsets import SET_STATUS as SET_STATUS
from atlas.tools.toolsets import SUBAGENT_TOOLS as SUBAGENT_TOOLS
from atlas.tools.toolsets import USERS_APPS as USERS_APPS
from atlas.tools.toolsets import drives_the_screen as drives_the_screen
from atlas.tools.toolsets import tools_in as tools_in
from atlas.tools.typed_tools import EmptyParams as EmptyParams
from atlas.tools.typed_tools import parameters_from_model as parameters_from_model
from atlas.tools.typed_tools import schema_from_model as schema_from_model
from atlas.tools.typed_tools import typed_handler as typed_handler

logger = logging.getLogger(__name__)


type ServedTools = Callable[[sqlite3.Connection, Collection[str]], frozenset[str]]
_served: ServedTools | None = None
_working_served: ServedTools | None = None


def serve_tools_by(served: ServedTools) -> None:
    """Install the one check `tools_connected` asks which tools the user's connections serve."""
    global _served
    _served = served


def serve_working_tools_by(served: ServedTools) -> None:
    """Install the check `tools_working` asks which tools have a live connected account or Mac."""
    global _working_served
    _working_served = served


def connectable(context: ToolContext | None, connector: str) -> bool | None:
    """Whether the user can connect `connector` from the Connectors page on this server
    (`ProviderAccess.connectable`); None when the run has no providers to ask."""
    providers = context.services.providers if context else None
    return providers.connectable(connector) if providers is not None else None


def switched_on_somewhere(context: ToolContext, connector: str) -> bool:
    """Whether a Device on the device line now has `connector` switched on
    (`DeviceLine.switched_on`); False when the run reaches no Devices."""
    return context.services.devices is not None and bool(
        context.services.devices.switched_on(connector)
    )


FILES_FOLDER_READS = frozenset(
    {"SearchComputerFiles", "ListComputerFolder", "ListChangedComputerDocuments"}
)


def off_the_line(names: Collection[str], devices: object | None, *, asked: bool) -> frozenset[str]:
    """The tools among `names` that need a Mac app (`OnTheMac`) the user switched on for a Mac that
    is off the device line now (`DeviceLine.switched_on`), which a run leaves out of what it
    offers, so a sleeping Mac is never called. `devices` is untyped as the frozen prompt hands it,
    whose code the prompt's fingerprint pins."""
    if not isinstance(devices, DeviceLine):
        return frozenset()
    away = frozenset(
        name
        for name in names
        if isinstance(needs := needs_of(name), OnTheMac)
        and not needs.reaches(devices.switched_on(needs.connector))
        and stored_devices.with_connector(devices.database, needs.connector)
    )
    if asked or not files_locked(devices):
        return away
    return away | (FILES_FOLDER_READS & frozenset(names))


def files_locked(devices: DeviceLine | None) -> list[str]:
    """The names of the Macs on the device line with Files on while none of them has a folder of
    Files open to Atlas (`DeviceLine.files_open`); none while one has, or when the run reaches no
    Devices."""
    if devices is None or devices.files_open():
        return []
    return [device.name for device in devices.switched_on("mac_files")]


def _mac_away(name: str, context: ToolContext) -> str:
    devices = context.services.devices
    if not isinstance(needs := needs_of(name), OnTheMac) or devices is None:
        return ""
    if not (why := devices.unreachable(needs.connector)):
        return ""
    away = name in off_the_line((name,), context.services.devices, asked=True)
    return tool_error(why, **({"next": without_the_users_computer()} if away else {}))


def _back_on_the_line(
    context: ToolContext, offered: frozenset[str]
) -> tuple[ToolContext, frozenset[str]]:
    names = frozenset(tool["name"] for tool in context.catalog.left_out)
    back = names - off_the_line(names, context.services.devices, asked=context.asked_by_the_user)
    if not back:
        return context, offered
    tools = [tool for tool in context.catalog.left_out if tool["name"] in back]
    catalog = [*context.catalog.tool_catalog, *tools]
    return replace(
        context,
        catalog=replace(
            context.catalog, tool_catalog=catalog, offered=context.catalog.offered | back
        ),
    ), offered | back


def definitions(toolset: str, *, users_own: bool = False) -> list[JsonObject]:
    """The toolset's available tools as Responses API function tools, in the toolset's order,
    as work the user's own words started (`users_own`) is offered them, or other work is."""
    return [
        {
            "type": "function",
            "name": name,
            "description": tool.governance.effects.requested_action or schema["description"],
            "parameters": offered_parameters(name, schema, users_own=users_own),
            # Hermes's schemas leave parameters optional, which OpenAI's strict mode refuses.
            "strict": False,
        }
        for name in tools_in(toolset)
        if (tool := declared_now(name)) and (tool.check_fn is None or tool.check_fn())
        for schema in [_offered_schema(tool, toolset, users_own=users_own)]
    ]


def _offered_schema(tool: Declaration, toolset: str, *, users_own: bool) -> JsonObject:
    exposure = tool.exposure
    if exposure.for_others is not None and not users_own:
        return exposure.for_others
    return exposure.in_toolset(toolset) if exposure.in_toolset else tool.schema


async def dispatch(
    name: str, arguments: str, context: ToolContext, *, offered: Collection[str]
) -> ToolOutcome:
    """Run one call the model made, awaiting an async handler. Never raises: a tool it wasn't
    offered, arguments that are not a JSON object, and a handler that raises all come back as error
    results. A tool named by an old name, or given an argument by its old name (`atlas.tool_names`),
    runs as the tool it is now."""
    from atlas.tools.discovery import BRIDGES, DEFINED_ANYWHERE, defined

    context, offered = _back_on_the_line(context, current_names(offered))
    written, name = name, current_name(name)
    via_bridge = name == CALL_DYNAMIC_TOOL

    def missing() -> ToolOutcome:
        if away := _mac_away(name, context):
            return outcome_of(away)
        visible = offered
        if context.catalog.tool_catalog:
            toolset = context.run.toolset
            visible = set(offered) & (BRIDGES | (defined(toolset) if toolset else DEFINED_ANYWHERE))
        available = ", ".join(sorted(visible))
        return outcome_of(tool_error(f"Tool '{name}' does not exist. Available tools: {available}"))

    if name not in offered or declared_now(name) is None:
        return missing()
    parsed = parse_arguments(arguments)
    if parsed is None:
        invalid = {
            "error": "Invalid tool arguments",
            "message": "Tool arguments must be a valid JSON object; tool was not executed.",
        }
        return outcome_of(json.dumps(invalid, ensure_ascii=False))
    name, parsed = current_tool_call(written, parsed)
    if name not in offered or declared_now(name) is None:
        return missing()
    try:
        resolved = _resolve_dispatch(name, parsed, context, offered)
    except Exception as error:
        logger.exception("tool %s could not be resolved", name)
        return outcome_of(tool_error(f"Tool unavailable: {type(error).__name__}"))
    if isinstance(resolved, str):
        return outcome_of(resolved)
    name, parsed, to_file = resolved
    if (refused := _sealed_refusal(context, name)) is not None:
        return outcome_of(tool_error(refused))
    if (refused := call_refusal(context, name)) is not None:
        return outcome_of(tool_error(refused, category="not_permitted"))
    held = rolodex_held.of_run(context.database, context.run_state.task)
    try:
        with held, capture_sources(name, context.run_state.tool_call_id):
            outcome = await _dispatch_concrete(name, parsed, context, via_bridge=via_bridge)
            if outcome.parks:
                return outcome
            result = parse_arguments(outcome.output)
            if (waits := _waits_on_other_work(name, parsed, result or {}, context)) is not None:
                return waits
            from atlas.tools.research_authority import retain_financial_read

            retain_financial_read(name, parsed, context, outcome.output, outcome.ok)
            if outcome.ok:
                from atlas.store import work_area_rules

                work_area_rules.tool_used(context.database, context.session_id, name, parsed)
            if to_file and outcome.ok:
                from atlas.tools.saved import saved_file

                written = saved_file(context, name, outcome.output)
                outcome = replace(outcome, output=json.dumps(written, ensure_ascii=False))
            return replace(
                outcome,
                output=redact(outcome.output),
                summary=redact(outcome.summary),
                source_refs=current_sources(),
            )
    except Exception as error:
        logger.exception("tool %s failed", name)
        return outcome_of(tool_error(f"Tool execution failed: {type(error).__name__}: {error}"))


WAITS_ON_OTHER_WORK = (
    "Not run: other work of Atlas is working on {what} right now, and only one piece of work "
    "works on it at a time. This work waits for it and carries on once it ends or waits on the "
    "user. Then read it again before you act on it: that work may have changed it, its cards or "
    "its drafts."
)


def _waits_on_other_work(
    name: str, parsed: JsonObject, result: JsonObject | None, context: ToolContext
) -> ToolOutcome | None:
    tool = declared_now(name)
    if tool is None or context.run_state.task is None:
        return None
    effects = tool.governance.effects
    named = (
        [item for item in effects.open_items(parsed, result) if item] if effects.open_items else []
    )
    threads = _threads_of(effects, parsed, context) if result is None else []
    if not named and not threads:
        return None
    now = context.clock().timestamp()
    reads = result is not None or bool(effects.only_reads and effects.only_reads(parsed))
    holder = open_item_runs.touch(
        context.database, context.run_state.task, named, now=now, threads=threads, reads=reads
    )
    if holder is None:
        beside = open_item_runs.beside_a_waiting_card(
            context.database, context.run_state.task, threads, now=now
        )
        return (
            None
            if beside is None
            else ToolOutcome(tool_error(beside), False, "Another card waits on the user")
        )
    what = [f"Open item {item}" for item in named] + [f"thread {thread}" for _, thread in threads]
    return ToolOutcome(
        tool_error(WAITS_ON_OTHER_WORK.format(what=", ".join(what))),
        False,
        "Waiting for other work of Atlas",
        parks=True,
    )


def _threads_of(
    effects: Effects, parsed: JsonObject, context: ToolContext
) -> list[tuple[str, str]]:
    connection = context.action.action_connection_id
    found = context.action.target.found if context.action.target is not None else None
    thread = effects.in_thread(parsed, found) if effects.in_thread and connection else None
    return [(connection, thread)] if connection and thread else []


def _resolve_dispatch(
    name: str, parsed: JsonObject, context: ToolContext, offered: Collection[str]
) -> tuple[str, JsonObject, bool] | str:
    from atlas.tools.discovery import validate_call

    to_file = False
    if name == CALL_DYNAMIC_TOOL:
        call = validate_call(parsed, context)
        if isinstance(call, str):
            return call
        name, parsed, to_file = call.name, call.arguments, call.write_to_file
    tool = declared_now(name)
    if tool is None or name not in offered:
        return tool_error("This concrete tool is no longer permitted.", category="not_permitted")
    if tool.check_fn is not None and not tool.check_fn():
        return tool_error(
            f"{name} is no longer configured. Restore its connection/settings.",
            category="unavailable",
        )
    if attachment_claims.applies(tool) and (claimed := attachment_claims.refusal(parsed)):
        return tool_error(claimed)
    on_the_mac = on_the_users_mac(parsed, context)
    if isinstance(on_the_mac, str):
        return on_the_mac
    return name, on_the_mac, to_file


def on_the_users_mac(parsed: JsonObject, context: ToolContext) -> JsonObject | str:
    """A call an old Mac tool's name made with no Mac named (`tool_names.USERS_MAC`), on the user's
    one Mac; with no Mac, or several, why it can't go. Never on the cloud computer."""
    if parsed.get("machineId") != USERS_MAC:
        return parsed
    macs = [
        device for device in stored_devices.listed(context.database) if device.platform == "macos"
    ]
    if len(macs) != 1:
        return tool_error("Name the Mac: call ListMachines and pass its machineId.")
    return {**parsed, "machineId": macs[0].id}


async def _dispatch_concrete(
    name: str, parsed: JsonObject, context: ToolContext, *, via_bridge: bool
) -> ToolOutcome:
    heading, quiet, parsed = card_words_of(name, parsed)
    arrival = arrival_of(name, parsed, quiet, context)
    if isinstance(arrival, str):
        return outcome_of(tool_error(arrival))
    asks_approval, parsed = retry_of(name, parsed)
    context = replace(
        context,
        decision=replace(context.decision, dispatched=DispatchedCall(name, parsed, asks_approval)),
    )
    try:
        from atlas.tools.action_decision.before_a_call import decide_call

        decision = await decide_call(name, parsed, context)
        if isinstance(decision, RunsNow | Held) and (
            waits := _waits_on_other_work(name, parsed, None, decision.context)
        ):
            return waits
        match decision:
            case RunsNow():
                ran = arrived(
                    context,
                    arrival,
                    await _run_now(name, parsed, decision, heading, via_bridge=via_bridge),
                )
                if isinstance(ran, ToolOutcome):
                    return ran
                output = ran
            case Held(context=held):
                assert held.decision.prepare_review is not None
                with capture_proposal() as review:
                    output = await held.decision.prepare_review(name, parsed, held)
                give_heading(held, heading)
                applied = arrived(
                    context, arrival, await _with_its_card(review.proposal, output, held)
                )
                return applied if isinstance(applied, ToolOutcome) else outcome_of(applied)
            case WaitsOnCard():
                if decision.takes_heading:
                    give_heading(context, heading)
                said = arrived(context, arrival, decision.output)
                return replace(outcome_of(said), ends_run=decision.ends_run)
            case _:
                return outcome_of(decision.output)
    except Exception as error:
        logger.exception("tool %s failed", name)
        output = tool_error(f"Tool execution failed: {type(error).__name__}: {error}")
    outcome = outcome_of(output)
    return replace(outcome, ends_run=_ends_run(name, parsed, outcome.ok, output))


async def _run_now(
    name: str, parsed: JsonObject, decision: RunsNow, heading: object, *, via_bridge: bool
) -> str | ToolOutcome:
    from atlas.authority import guarded
    from atlas.tools.research_authority import dispatch_guard, preflight

    context = decision.context
    preflight(name, parsed, context)
    read_guard = dispatch_guard(name, parsed, context)
    context = replace(context, decision=replace(context.decision, authority_guard=read_guard))
    with guarded(read_guard), capture_problems() as problems, capture_proposal() as said:
        output = _registered(name).handler(parsed, context)
        if inspect.isawaitable(output):
            output = await output
    if decision.let_go is not None:
        from atlas.tools import reviewed_receipts

        reviewed_receipts.record(name, parsed, output, context, decision.let_go)
    give_heading(context, heading)
    if via_bridge and problems and (result := parse_arguments(output)) is not None:
        result["connection_problems"] = problems
        output = json.dumps(result, ensure_ascii=False)
    return await _with_its_card(said.proposal, output, context)


NO_CARD_DESK = "No requested-action executor is connected."


async def _with_its_card(
    proposal: Proposal | None, output: str, context: ToolContext
) -> str | ToolOutcome:
    if proposal is None or context.run_state.task is None:
        return output
    if context.decision.card_desk is None:
        return outcome_of(tool_error(NO_CARD_DESK))
    return await context.decision.card_desk.apply(proposal, output, context)


def _registered(name: str) -> Declaration:
    if (tool := declared_now(name)) is None:
        raise KeyError(name)
    return tool


def _ends_run(name: str, parsed: JsonObject, ok: bool, output: str) -> bool:
    ending = _registered(name).lifecycle.ends_run
    result = parse_arguments(output) or {}
    ends = ending(FinishedCall(parsed, result, ok)) if callable(ending) else ok and ending
    return ends or result.get("uncertain") is True


RETIRED = frozenset({"ReadRetainedSource"})


def assemble_tools(
    toolset: str,
    allowed: Collection[str] | None = None,
    *,
    users_own: bool = False,
    unserved: Collection[str] = (),
) -> tuple[list[JsonObject], list[JsonObject]]:
    """The toolset's defined tools with the bridges, and the pinned concrete catalog, narrowed
    before assembling: to `allowed` for a session already pinned, else to the toolset less the
    retired tools."""
    from atlas.tools.discovery import assemble, defined

    concrete = definitions(toolset, users_own=users_own)
    defining = defined(toolset) - frozenset(unserved)
    if allowed is not None:
        return assemble([tool for tool in concrete if tool["name"] in allowed], defining)
    return assemble([tool for tool in concrete if tool["name"] not in RETIRED], defining)


def unserved_sent(database: sqlite3.Connection, toolset: str) -> frozenset[str]:
    """The tools a kind of run sends only while the user's connections serve them
    (`discovery.sent_while_served`: a chat's news tools) that none serves now, such as Reddit's
    before it is connected."""
    from atlas.tools.discovery import sent_while_served

    names = sent_while_served(toolset)
    return names - tools_connected(database, names)


_ROOT_KEEPS = frozenset({"TodoWrite", "WriteFile", "EditFile", "GetUserVoice", "SetWritingFirst"})
_COMMAND_TOOLS = frozenset({"Shell", "AwaitShell"})


def kind_tools(
    kind: RunKind,
    *,
    pinned: frozenset[str] | None = None,
    renamed: bool = False,
    working: frozenset[str] | None = None,
    users_own: bool = False,
    unserved: frozenset[str] = frozenset(),
) -> tuple[list[JsonObject], list[JsonObject]]:
    """The tools a session of `kind` pins, its defined tools with the bridges, and its catalog: its
    toolset's (`assemble_tools`), or for a session that already pinned some (`pinned`) narrowed to
    those again."""
    if pinned is None:
        return assemble_tools(kind.toolset, allowed=working, users_own=users_own, unserved=unserved)
    root = not kind.sealed and not kind.subagent
    if root and renamed:
        return assemble_tools(kind.toolset, users_own=users_own, unserved=unserved)
    if root:
        pinned = pinned | _ROOT_KEEPS
        if kind.name == "chat":
            pinned = pinned | defined_tools(kind.toolset)
    return assemble_tools(kind.toolset, allowed=pinned, users_own=users_own, unserved=unserved)


@dataclass(frozen=True)
class ToolFacts:
    """What a Subagent's tools depend on beyond its kind: its parent's tools, whether a quote the
    user paid covers its task family, whether a command has somewhere to run, and readonly."""

    parent_offered: frozenset[str]
    paid: bool
    runs_commands: bool
    readonly: bool


def subagent_tools(kind: RunKind, facts: ToolFacts) -> frozenset[str]:
    """The tools a Subagent of `kind` may use, narrowed from its toolset: its type's manifest's
    (`subagent_manifest`) of those its parent was offered, the browser and Screen the parent may
    only look at (a computerUse Subagent drives them), the user's own apps for a type that drives
    them, Atlas's own lookups only while a paid quote covers them, and the command tools only where
    a command can run."""
    assert kind.subagent_type in SUBAGENT_TYPES, "only a Subagent kind is narrowed so"
    manifest = subagent_manifest(kind.subagent_type, readonly=facts.readonly)
    parent = facts.parent_offered
    drives = drives_the_screen() if "ReadPageElements" in parent else frozenset[str]()
    if kind.subagent_type in ONLY_IN_CHAT:
        drives |= DRIVES_THE_USERS_COMPUTER
    return frozenset(
        tool
        for tool in parent | drives
        if tool in manifest.gives
        and (facts.paid or tool not in ATLAS_LOOKUPS)
        and (facts.runs_commands or tool not in _COMMAND_TOOLS)
    )


def defined_tools(toolset: str, size: PromptSize = "full") -> frozenset[str]:
    """The tools a kind of run defines in every request (`discovery.defined`, by `size`): a
    chat's always-sent tools less the two dynamic ones, or the shared core and the run's own."""
    from atlas.tools.discovery import defined

    return defined(toolset, size)


def capability_names(tools: Sequence[JsonObject], catalog: Sequence[JsonObject]) -> frozenset[str]:
    """All pinned permitted capabilities, distinct from eagerly offered definitions."""
    from atlas.tools.discovery import permitted_names

    return permitted_names(tools, catalog)


def concrete_call(name: str, arguments: str) -> tuple[str, str]:
    """Actual step identity, without changing the bridge recorded in model history."""
    from atlas.tools.discovery import resolved_call

    return resolved_call(name, arguments)


def call_guides(name: str, arguments: str, context: ToolContext) -> dict[str, str]:
    """The connector guides a concrete call follows, by app name, as the tool lookup names them
    (`discovery_tools.call_guides`), for the harness's guide reminder."""
    from atlas.tools.discovery import call_guides as guides

    return guides(name, arguments, context)


def _clone_refusal(context: ToolContext, name: str) -> str | None:
    """Enforce a clone Subagent's manifest at call time so its frozen tools stay byte-identical to
    the parent's for prompt-cache sharing while withholding forbidden tools deterministically."""
    task = context.run_state.task
    if task is None or task.subagent_type != "clone":
        return None
    if name in (GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL):
        return None
    manifest = subagent_manifest("clone", readonly=bool(task.readonly))
    if name not in manifest.gives:
        reason = manifest.reason(name) or "This tool is not permitted for a clone Subagent."
        return f"{name} is not permitted for a clone Subagent: {reason}"
    if name in _COMMAND_TOOLS and not (
        config.has_cloud_computer()
        or bool(stored_devices.with_connector(context.database, "mac_commands"))
    ):
        return f"{name} is not available here: no cloud computer or Mac shell is connected."
    if name in ATLAS_LOOKUPS and not sales_quotes.accepted(context.database, task):
        return f"{name} is not permitted for a clone Subagent without an accepted quote."
    return None


def _readonly_refusal(context: ToolContext, name: str) -> str | None:
    """Enforce a readonly run's manifest at call time, even for direct concrete calls."""
    task = context.run_state.task
    if task is None or not task.readonly or task.subagent_type == "clone":
        return None
    if name in (GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL):
        return None
    if task.subagent_type in SUBAGENT_TYPES or task.subagent_type in BACKGROUND_TYPES:
        manifest = subagent_manifest(task.subagent_type, readonly=True)
        if name not in manifest.gives:
            reason = manifest.reason(name) or "This tool is not permitted for a readonly Subagent."
            return f"{name} is not permitted for a readonly Subagent: {reason}"
        return None
    if changes_something(name):
        return f"{name} is not permitted for a readonly run."
    return None


def call_refusal(context: ToolContext, name: str) -> str | None:
    """Refusal reason for a clone or readonly subagent calling `name`, or None if permitted."""
    return _clone_refusal(context, name) or _readonly_refusal(context, name)


def _sealed_refusal(context: ToolContext, name: str) -> str | None:
    kind = context.run.kind
    if not kind.sealed:
        return None
    toolset = kind.toolset
    if name not in {*tools_in(toolset), GET_DYNAMIC_TOOLS}:
        return f"This run only permits its own tools ({toolset})."
    if toolset == "financial" and changes_something(name):
        return "Financial research only permits its checked read capabilities."
    return None


def subagent_manifest(
    subagent_type: SubagentType | BackgroundType, *, readonly: bool = False
) -> Manifest:
    """The tools a Subagent of `subagent_type` gets of every registered tool, and why it lacks each
    of the rest (`subagent_types`). A `readonly` one also lacks every tool that changes something
    (`changes_something`) or leaves something behind outside its own notes."""
    manifest = manifests(registered_names())[subagent_type]
    return readonly_manifest(manifest, changes_something) if readonly else manifest


def tools_connected(database: sqlite3.Connection, names: Collection[str]) -> frozenset[str]:
    """The tools among `names` the user's stored connections and Macs serve now, for the chat's
    catalog (`connected_tools.tools_connected`); every one of them until that check is installed
    with the tools."""
    return _served(database, names) if _served is not None else frozenset(names)


def tools_working(database: sqlite3.Connection, names: Collection[str]) -> frozenset[str]:
    """The tools among `names` backed by an active (`connected`) connection or Mac."""
    if _working_served is not None:
        return _working_served(database, names)
    return tools_connected(database, names)


def disclosure_refused(context: ToolContext, name: str) -> bool:
    """Whether sealed, clone, or readonly manifest rules forbid disclosing `name` in `context`."""
    return _sealed_refusal(context, name) is not None or call_refusal(context, name) is not None


def narrow_tools(
    tools: list[JsonObject], catalog: list[JsonObject], allowed: Collection[str]
) -> tuple[list[JsonObject], list[JsonObject]]:
    """Narrow concrete capabilities first, so bridges cannot restore a withheld child tool. The
    tools `tools` defined stay defined while allowed; the rest stay discoverable."""
    from atlas.tools.discovery import assemble

    if not catalog:
        return [tool for tool in tools if tool["name"] in allowed], []
    return assemble(
        [tool for tool in catalog if tool["name"] in allowed], {tool["name"] for tool in tools}
    )


async def invoke_reviewed(name: str, arguments: JsonObject, context: ToolContext) -> str:
    """Server-only execution of the exact stored sending card; model arguments grant no bypass."""
    from atlas.store.approvals import find_card

    card = find_card(context.database, context.action.reviewed_card_id or "")
    if (
        card is None
        or card.status != "sending"
        or card.kind not in ("tool.action", AUTO_REVIEW_CARD)
        or card.payload["tool"] != name
        or card.payload["arguments"] != arguments
    ):
        return tool_error("This call does not match an approved action card.")
    now, called = current_tool_call(name, arguments)
    given = on_the_users_mac(called, context)
    if isinstance(given, str):
        return given
    output = _registered(now).handler(given, context)
    return await output if inspect.isawaitable(output) else output
