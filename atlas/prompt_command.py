"""`atlas prompt`: the system prompt and tools one kind of run sends the model, frozen by the
engine's own code (`frozen_prompt.frozen`, as `Agent.run` freezes a session's) for a sample user in
a throwaway ATLAS_HOME, then each section's size. It reaches no network and leaves the profile's own
home and the process's environment as they were."""

import argparse
import base64
import json
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import uuid
import zoneinfo
from collections.abc import Generator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import cast

import yaml
from pydantic import SecretStr

from atlas import config, paths
from atlas import hosted_mcp_catalog as hosted
from atlas.devices.devices import CONNECTOR_NAMES
from atlas.harness import assignment, frozen_prompt
from atlas.harness.delegation import subagent_tools
from atlas.harness.prompt import Surface, Trigger
from atlas.integrations.tavily import KEY_NAME as SEARCH_KEY
from atlas.linear_event_setup import CommandParsers
from atlas.model_providers import PROVIDERS, ProviderName, ServerModel
from atlas.proactive import routine_block
from atlas.store import custom_mcp, devices, model_keys, routines, sessions, tasks
from atlas.store.connections import PROVIDER_NAMES, save_connection
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.store.sessions import JsonObject
from atlas.tools.registry import SUBAGENT_TYPES, SubagentType, capability_names


@dataclass(frozen=True)
class _Run:
    """How the engine starts one kind of run: `Agent.run`'s arguments at its call site."""

    trigger: Trigger
    toolset: str
    surface: Surface | None = None
    subagent_type: str | None = None
    # The context tier the call site passes, where it passes one: a sample of it.
    instructions: str | None = None


_BRIEF = (
    "Write the pre-meeting brief for the 2pm call with Dana Lee (Acme Corp) about the renewal, "
    "following the meeting-brief skill."
)
_ASSIGNMENT = "Find Acme Corp's last three emails about the renewal and summarise what they asked."
_ASKED = "Get me ready for the Acme renewal call."

# Each kind of run, named as the code names its surface, toolset or Subagent type, with the call
# site that starts it.
RUNS: dict[str, _Run] = {
    "chat": _Run("chat", "chat"),  # api/ws.py
    "compose": _Run("compose", "compose"),  # compose/compose.py
    "discussion": _Run("job", "discussion", "chat"),  # api/executions.py: a card's
    "brief_discussion": _Run("job", "brief_discussion", "chat"),  # api/executions.py: a brief's
    "wake": _Run("event", "wake_up"),  # proactive/events.py: a Wake-up
    "connection_assessment": _Run("event", "connection_assessment"),  # proactive/events.py
    "first_discovery": _Run("event", "first_discovery"),  # proactive/events.py
    "sign_in": _Run("event", "sign_in"),  # store/login_cards.py
    "routine": _Run("job", "routine", "routine", "routineRun"),  # proactive/scheduler.py
    "openItemCheck": _Run("job", "proactive", "routine", "openItemCheck"),  # the same
    "brief": _Run("event", "brief", None, "brief", _BRIEF),  # api/brief_execution.py
    "round": _Run("round", "round", "coordinator"),  # api/rounds.py
    "coordinator": _Run("job", "coordinator", "coordinator"),  # api/coordinator.py
    "financial": _Run("job", "financial", "financial", "financial"),  # api/financial.py
    "rolodex": _Run("job", "rolodex_reading", "rolodex"),  # api/rolodex_reading.py
    "rolodex_check": _Run("job", "rolodex_check", "rolodex"),  # api/rolodex_checks.py
    "tidy_up": _Run("round", "tidy_up", "tidy_up"),  # api/tidy_up.py
    "settle": _Run("round", "tidy_up", "settle"),  # api/notification_settle.py
    "items_cleanup": _Run("round", "tidy_up", "items_cleanup"),  # api/tidy_up.py
    # harness/delegation.py: a Subagent the user's chat starts with Task.
    **{kind: _Run("job", "child", subagent_type=kind) for kind in SUBAGENT_TYPES},
}

USER_NAME = "Sam Rivera"
USER_ADDRESS = "sam@example.com"
# A sales user's usual apps, by the ids `PROVIDER_NAMES` keys them by.
CONNECTED = ("google", "slack", "hubspot", "apollo", "linear")
# The Mac apps switched on in the desktop app, by `CONNECTOR_NAMES`' ids.
MAC_APPS = ("imessage", "apple_notes", "mac_files")
TIMEZONE = "America/New_York"
# The sample user's own model on a provider's key, or on a model server at this address.
_OWN_KEY = SecretStr("sk-sample-own-model-key")
_SERVER = ServerModel("http://127.0.0.1:11434/v1", window=65_536, acts=True, sees=False)


@dataclass(frozen=True)
class SampleUser:
    """The profile the prompt is built for. A connected id is a provider's (`PROVIDER_NAMES`) or
    a hosted MCP server's (`hosted_mcp_catalog`); an empty `mac` means no Mac on the device line.
    `own_model` names the provider of the user's own model key, the model server included; None
    runs on Atlas's model."""

    model: str
    connected: tuple[str, ...] = CONNECTED
    mac: tuple[str, ...] = MAC_APPS
    cloud_computer: bool = True
    search_key: bool = True
    timezone: str = TIMEZONE
    trials: tuple[str, ...] = field(default=())
    readonly: bool = False
    own_model: ProviderName | None = None


@dataclass(frozen=True)
class Dump:
    prompt: str
    tools: list[JsonObject]


def dump(kind: str, user: SampleUser, *, now: datetime) -> Dump:
    """The system prompt and tools a run of `kind` (`RUNS`) freezes for `user` at `now`, built in a
    throwaway ATLAS_HOME holding only that user."""
    run = RUNS[kind]
    with _throwaway_home(user), closing(connect()) as database:
        _set_up(database, user, now)
        if run.toolset == "child":
            prompt, tools = _subagent(database, run, user, now)
        else:
            prompt, tools = _frozen(database, run, user, now, _instructions(database, run, now))
    return Dump(prompt, tools)


@contextmanager
def _throwaway_home(user: SampleUser) -> Generator[None]:
    """ATLAS_HOME a new folder with `user`'s config.yaml (and cloud computer key), the search
    key set or not, and a Vault key of its own to seal a sample model key with, each put back as
    it was after."""
    kept = {name: os.environ.get(name) for name in ("ATLAS_HOME", SEARCH_KEY, "ATLAS_VAULT_KEY")}
    with tempfile.TemporaryDirectory(prefix="atlas-prompt-") as home:
        os.environ["ATLAS_HOME"] = home
        os.environ["ATLAS_VAULT_KEY"] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
        if user.search_key:
            os.environ[SEARCH_KEY] = "sample-search-key"  # never sent: nothing here searches
        else:
            os.environ.pop(SEARCH_KEY, None)
        try:
            settings: dict[str, object] = {"timezone": user.timezone, "rep_name": USER_NAME}
            if user.cloud_computer:
                settings["cloud_computer"] = "https://cloud-computer.invalid"
                paths.cloud_computer_key().parent.mkdir(parents=True, exist_ok=True)
                paths.cloud_computer_key().write_text("sample-key")
            if user.trials:
                settings["token_trials"] = dict.fromkeys(user.trials, True)
            paths.config_file().write_text(yaml.safe_dump(settings))
            yield
        finally:
            for name, value in kept.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value


def _set_up(database: sqlite3.Connection, user: SampleUser, now: datetime) -> None:
    """The user's connections, hosted MCP servers, Mac and own model, stored as connecting and
    saving them stores them."""
    if user.own_model is not None:
        server = _SERVER if PROVIDERS[user.own_model].base_url is None else None
        model = PROVIDERS[user.own_model].default_model
        model_keys.save(
            database, user.own_model, model, _OWN_KEY, now=now.timestamp(), server=server
        )
    presets = {preset.id: preset for preset in hosted.presets()}
    for app in user.connected:
        if app in presets:
            preset = presets[app]
            custom_mcp.save(
                database,
                name=preset.name,
                url=preset.url,
                auth=preset.auth,
                tools=[],
                now=now.timestamp(),
                preset_id=preset.id,
            )
        else:
            save_connection(
                database,
                provider=app,
                address=USER_ADDRESS,
                name=USER_NAME,
                scopes=(),
                now=now.timestamp(),
            )
    if user.mac:
        devices.seen(
            database,
            "sample-mac",
            name=f"{USER_NAME}'s MacBook Pro",
            platform="macos",
            connectors=user.mac,
            now=now.timestamp(),
        )


def _frozen(
    database: sqlite3.Connection,
    run: _Run,
    user: SampleUser,
    now: datetime,
    instructions: str | None,
    session_id: str | None = None,
) -> tuple[str, list[JsonObject]]:
    return frozen_prompt.frozen(
        database,
        session_id or uuid.uuid4().hex,
        trigger=run.trigger,
        toolset=run.toolset,
        instructions=instructions,
        now=now,
        zone=config.rep_timezone(),
        surface=run.surface,
        model=user.model,
        subagent=(run.subagent_type, user.readonly),
    )


def _instructions(database: sqlite3.Connection, run: _Run, now: datetime) -> str | None:
    """The run's context tier: a sample routine's block for a routine's run or an Open item's
    check, as the scheduler passes it, else the call site's own (`_Run.instructions`)."""
    if run.subagent_type not in ("routineRun", "openItemCheck"):
        return run.instructions
    routine = routines.save(
        database,
        routine_id=None,
        name="Monday pipeline review",
        instruction="Every Monday at 8am, review my open HubSpot deals and flag the ones at risk.",
        schedule="0 8 * * 1",
        timezone=TIMEZONE,
        enabled=True,
        next_at=now.timestamp() + 3600,
        now=now.timestamp(),
        trigger_json=json.dumps({"kind": "schedule", "cron": "0 8 * * 1", "timezone": None}),
    )
    return routine_block.text(database, routine, config.rep_timezone())


def _subagent(
    database: sqlite3.Connection, run: _Run, user: SampleUser, now: datetime
) -> tuple[str, list[JsonObject]]:
    """A Subagent the user's chat starts: the chat frozen and its task begun, then the child frozen
    and narrowed to its type's tools, as `Delegations` and `Agent.run` do."""
    parent_session = uuid.uuid4().hex
    _, chat_tools = _frozen(database, RUNS["chat"], user, now, None, parent_session)
    message = sessions.add_message(
        database, parent_session, sessions.Message("user", _ASKED), now=now.timestamp()
    )
    parent = tasks.begin(
        database,
        session_id=parent_session,
        message_id=message,
        instruction=_ASKED,
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=now.timestamp(),
    )
    kind = cast(SubagentType, run.subagent_type)
    allowed = subagent_tools(
        database,
        kind,
        readonly=user.readonly,
        parent=parent,
        offered=capability_names(chat_tools, frozen_tool_catalog(database, parent_session)),
    )
    child = uuid.uuid4().hex
    subagent = (kind, user.readonly)
    prompt, tools = frozen_prompt.frozen(
        database,
        child,
        trigger=run.trigger,
        toolset=run.toolset,
        instructions=assignment.instructions(database, parent, _ASSIGNMENT),
        now=now,
        zone=config.rep_timezone(),
        surface=None,
        model=user.model,
        parent_id=parent.id,
        subagent=subagent,
    )
    prompt, tools, _ = frozen_prompt.narrowed(
        database,
        child,
        (prompt, tools, frozen_tool_catalog(database, child)),
        allowed,
        lambda session_id: frozen_prompt.rebuilt(
            database,
            session_id,
            model=user.model,
            parent_id=parent.id,
            subagent=subagent,
        ),
    )
    return prompt, tools


# A section starts at a heading of the first two levels or a block's opening tag at the top level.
_HEADING = re.compile(r"^#{1,2} \S")
_BLOCK = re.compile(r"^<([a-z_]+)(?: [^>]*)?>$")
ESTIMATE = "four characters a token (UTF-8 bytes / 4, rounded up), as request_size.py estimates"


def tokens(text: str) -> int:
    """`text`'s estimated tokens: `ESTIMATE`."""
    return (len(text.encode()) + 3) // 4


def sections(prompt: str) -> list[tuple[str, str]]:
    """The prompt's sections in order, each named by its first line: a `#` or `##` heading or a
    top-level block's opening tag (`<agent_skills>`); what comes before the first is the opening,
    and what follows a block before the next is "(after <block>)". Every line of the prompt is in
    exactly one section."""
    found: list[tuple[str, list[str]]] = [("(opening)", [])]
    inside: str | None = None
    closed: str | None = None
    for line in prompt.split("\n"):
        if inside is None and (_HEADING.match(line) or _BLOCK.match(line)):
            found.append((line, []))
            block = _BLOCK.match(line)
            inside, closed = (block.group(1) if block else None), None
        elif inside is not None and line == f"</{inside}>":
            inside, closed = None, inside
            found[-1][1].append(line)
            continue
        elif closed is not None and line.strip():
            found.append((f"(after <{closed}>)", []))
            closed = None
        found[-1][1].append(line)
    return [(name, "\n".join(lines)) for name, lines in found if any(lines)]


def summary(kind: str, user: SampleUser, made: Dump) -> str:
    """Each section's size and the tool list's, in characters and estimated tokens."""
    run = RUNS[kind]
    sent = json.dumps(made.tools)
    rows = [(len(text), tokens(text), name[:70]) for name, text in sections(made.prompt)]
    rows += [
        (len(made.prompt), tokens(made.prompt), f"System prompt: {len(rows)} sections"),
        (len(sent), tokens(sent), f"Tool list ({len(made.tools)} tools, as JSON)"),
        (len(made.prompt) + len(sent), tokens(made.prompt) + tokens(sent), "Prompt and tools"),
    ]
    largest = sorted(made.tools, key=lambda tool: -len(json.dumps(tool)))[:5]
    subagent = f", Subagent type {run.subagent_type}" if run.subagent_type else ""
    return "\n".join(
        [
            f"A {kind} run (trigger {run.trigger}, toolset {run.toolset}, surface "
            f"{run.surface or 'from its trigger'}{subagent}) on {user.model}.",
            f"Sample user: {USER_NAME}; connected {', '.join(user.connected) or 'nothing'}; "
            f"own model {user.own_model or 'none'}; "
            f"Mac apps {', '.join(user.mac) or 'none'}; cloud computer "
            f"{'yes' if user.cloud_computer else 'no'}; search key "
            f"{'yes' if user.search_key else 'no'}; time zone {user.timezone}; token trials "
            f"{', '.join(user.trials) or 'none'}. Memory and the Rolodex are empty.",
            f"Tokens are estimated at {ESTIMATE} a request.",
            "",
            f"{'chars':>9} {'~tokens':>8}  section",
            *(f"{chars:>9,} {estimate:>8,}  {name}" for chars, estimate, name in rows),
            "Largest tools: "
            + ", ".join(
                f"{tool.get('name')} {len(json.dumps(tool)):,} (~{tokens(json.dumps(tool)):,})"
                for tool in largest
            ),
        ]
    )


def add_command(commands: CommandParsers) -> None:
    """`atlas prompt`."""
    command = commands.add_parser(
        "prompt",
        help="print the system prompt and tools a kind of run sends the model, for a sample user",
    )
    command.description = (
        "Build the system prompt and tool list a run sends the model through the engine's own "
        "code, for a sample user in a throwaway ATLAS_HOME (no network, no keys, the profile's "
        "own home untouched), then each section's size. The sample user: the model "
        f"config/models.yaml configures, connected to {', '.join(CONNECTED)}, a Mac with "
        f"{', '.join(MAC_APPS)} switched on, a cloud computer and a search key."
    )
    command.add_argument(
        "--surface",
        choices=list(RUNS),
        default="chat",
        help="the kind of run, as the code names its surface, toolset or Subagent type",
    )
    command.add_argument("--model", help="the model (default: config/models.yaml's)")
    command.add_argument(
        "--connected",
        default=",".join(CONNECTED),
        help="the connected apps' ids, comma-separated ('' for none): a provider's or a hosted "
        "MCP server's",
    )
    command.add_argument(
        "--mac",
        default=",".join(MAC_APPS),
        help=f"the Mac apps switched on ('' for no Mac): {', '.join(CONNECTOR_NAMES)}",
    )
    command.add_argument("--no-cloud-computer", action="store_true")
    command.add_argument("--no-search-key", action="store_true")
    command.add_argument("--timezone", default=TIMEZONE, help="the user's IANA time zone")
    command.add_argument(
        "--trial", action="append", choices=config.TOKEN_TRIALS, default=[], help="a token trial"
    )
    command.add_argument("--readonly", action="store_true", help="a readonly Subagent")
    command.add_argument(
        "--own-model",
        choices=list(PROVIDERS),
        help="the provider of the user's own model key (model-server: their own model server)",
    )
    command.add_argument("--summary", action="store_true", help="print only the sizes")


def run_command(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Print the dump `args` ask for; exits 2 naming the valid choices for an unknown app id,
    Mac app, model or time zone."""
    run = RUNS[args.surface]
    user = SampleUser(
        model=_model(args.model, run, parser),
        connected=_apps(args.connected, parser),
        mac=_listed(args.mac, list(CONNECTOR_NAMES), "Mac app", parser),
        cloud_computer=not args.no_cloud_computer,
        search_key=not args.no_search_key,
        timezone=_zone(args.timezone, parser),
        trials=tuple(args.trial),
        readonly=args.readonly,
        own_model=args.own_model,
    )
    made = dump(args.surface, user, now=datetime.now(UTC))  # noqa: TID251 - a developer command, stamped with real time
    if not args.summary:
        sys.stdout.write(f"=== System prompt ({args.surface} on {user.model}) ===\n")
        sys.stdout.write(made.prompt + "\n")
        sys.stdout.write(f"=== Tools ({len(made.tools)}, as sent) ===\n")
        sys.stdout.write(json.dumps(made.tools, indent=2, ensure_ascii=False) + "\n")
        sys.stdout.write("=== Summary ===\n")
    sys.stdout.write(summary(args.surface, user, made) + "\n")


def _model(named: str | None, run: _Run, parser: argparse.ArgumentParser) -> str:
    """`named`, else the model the run's Subagent type runs on, else the profile's."""
    default = config.language_model().model
    model = named or config.subagent_models().get(run.subagent_type or "", default)
    llm = cast(dict[str, dict[str, object]], yaml.safe_load(paths.models_file().read_text()))
    apis = list(cast(dict[str, str], llm["llm"]["apis"]))
    if model not in apis:
        parser.exit(2, f"atlas prompt: no model {model!r}. Models: {', '.join(apis)}\n")
    return model


def _apps(given: str, parser: argparse.ArgumentParser) -> tuple[str, ...]:
    providers = sorted(set(PROVIDER_NAMES) - {"custom_mcp"})
    servers = sorted(preset.id for preset in hosted.presets())
    apps = _ids(given)
    if unknown := [app for app in apps if app not in providers and app not in servers]:
        parser.exit(
            2,
            f"atlas prompt: no app with id {unknown[0]!r}.\nApp ids: {', '.join(providers)}\n"
            f"Hosted MCP server ids: {', '.join(servers)}\n",
        )
    return apps


def _listed(
    given: str, valid: Sequence[str], what: str, parser: argparse.ArgumentParser
) -> tuple[str, ...]:
    ids = _ids(given)
    if unknown := [each for each in ids if each not in valid]:
        parser.exit(2, f"atlas prompt: no {what} {unknown[0]!r}. Ids: {', '.join(valid)}\n")
    return ids


def _zone(given: str, parser: argparse.ArgumentParser) -> str:
    try:
        zoneinfo.ZoneInfo(given)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        parser.exit(2, f"atlas prompt: {given!r} isn't an IANA time zone, such as {TIMEZONE}\n")
    return given


def _ids(given: str) -> tuple[str, ...]:
    return tuple(each.strip() for each in given.split(",") if each.strip())
