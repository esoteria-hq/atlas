"""Which coding agent does a coding job, and where (`CodingAgent`)
(docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md)."""

import json
from dataclasses import dataclass

from atlas import files_computer
from atlas.coding_agent_kinds import (
    ATLAS,
    CLOUD_COMPUTER,
    DEFAULT_AGENT,
    KINDS,
    MAC,
    OPEN_SOURCE_SECRETS,
    PI,
    CodingAgentName,
    Place,
    coding_agent,
    is_acp_agent,
    kind_of,
    place,
    users,
)
from atlas.config_coding_agents import (
    agent_display_name,
    harness_spec_for,
    offered_coding_agents,
    offered_own_agents,
    users_coding_agents_on,
)
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.store import coding_agent_choices
from atlas.tools.arguments import flag, text
from atlas.tools.cloud_computer_asks import saved_secrets
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

ASK_WHERE: dict[str, str] = {
    "claude_code": (
        "Before the user's Claude Code takes its first job, ask the user in a short message where"
        " it should run, then launch again with `where`. On Atlas's cloud computer, it works with"
        " their Claude API key, which they give through the private form for keys, never in the"
        " chat. On their {computer}, it works under their own sign-in there, the only place a"
        " Claude Pro"
        " or Max subscription works. Their answer is remembered for later jobs."
    ),
    "codex": (
        "Before the user's Codex takes its first job, ask the user in a short message where it"
        " should run, then launch again with `where`. On Atlas's cloud computer, they sign in to"
        " Codex there once with their ChatGPT account (a link and a one-time code they open on any"
        " device), kept there for later jobs, or give an OpenAI API key through the private form"
        " for keys, never in the chat. On their {computer}, it works under their own sign-in"
        " there. Their answer is remembered for later jobs."
    ),
    "pi": (
        "Before Pi takes its first job, ask the user in a short message whether Pi should run on"
        " their {computer} (using their local Pi installation and config) or on the cloud"
        " computer, then launch again with `where`. Their answer is remembered for later jobs."
    ),
}
_ASK_WHERE_ACP = (
    "Before {agent} takes its first job, ask the user in a short message whether it should run on"
    " their {computer} (using their local installation and config) or on the cloud computer, then"
    " launch again with `where`. Their answer is remembered for later jobs."
)
_PLACE_WORDS: dict[Place, str] = {
    "cloud_computer": "; {agent} runs on the cloud computer",
    "mac": "; {agent} runs on their {computer}",
}
_NO_KEY = (
    "The user's Claude API key isn't saved, so their Claude Code can't sign in on the cloud"
    " computer. Ask for it with RequestSecret (name ANTHROPIC_API_KEY, label 'Claude API key',"
    " from the Claude Console's API keys page), never in the chat, and launch again once it's"
    " saved; a Claude Pro or Max subscription doesn't sign in there, only a key. Where you can't"
    " ask, say in your result that the key is missing."
)
_ATLAS_INSTEAD = (
    " Tell the user so in words, and that Atlas's coding agent can do the job: launch with agent"
    " atlas when they want it."
)


def switched_off(agent: str | None, *, its_job: bool = False) -> str | None:
    """Why `agent` takes no work now: closed-source `claude_code`/`codex` while config.yaml has it
    switched off, or a custom ACP harness that was removed from Settings; None when offered."""
    if is_acp_agent(agent):
        if harness_spec_for(agent) is not None:
            return None
        name = agent_display_name(agent or "")
        if its_job:
            return (
                f"This job's coding harness ({name}) was removed from Settings, so it takes no"
                f" more work; get, list and dump still read the job.{_ATLAS_INSTEAD}"
            )
        return f"Coding harness {name} isn't configured in Settings.{_ATLAS_INSTEAD}"
    own = users(agent)
    if own is None or own in users_coding_agents_on():
        return None
    name = KINDS[own].name
    if its_job:
        return (
            f"This job's coding agent, the user's own {name}, isn't available in Atlas yet, so it"
            f" takes no more work; get, list and dump still read the job.{_ATLAS_INSTEAD}"
        )
    return f"The user's own {name} isn't available in Atlas yet.{_ATLAS_INSTEAD}"


def offered() -> tuple[CodingAgentName, ...]:
    """Every coding agent a job may go to now."""
    return offered_coding_agents()


def agent_is() -> str:
    """What the model is told `agent` takes, of the coding agents offered now."""
    *others, last = offered()
    return f"`agent` is {', '.join(others)} or {last}." if others else f"`agent` is {last}."


@dataclass(frozen=True)
class Chosen:
    """The coding agent a job goes to and where it runs."""

    agent: CodingAgentName
    where: Place


def chosen(args: JsonObject, context: ToolContext) -> Chosen | str:
    """The coding agent and place a launch goes to; else what the run is told instead: to ask where
    it runs, to ask for their key, or why it can't run."""
    choices = coding_agent_choices.read(context.database)
    agent = text(args, "agent") or _default(choices)
    where = text(args, "where")
    named = place(where)
    if where is not None and named is None:
        return tool_error("`where` is cloud_computer or mac.")
    if agent == ATLAS:
        return Chosen(ATLAS, named or _default_place())
    resolved = coding_agent(agent)
    if resolved is None:
        return tool_error(agent_is())
    if (off := switched_off(resolved)) is not None:
        return tool_error(off)
    if named is not None:
        coding_agent_choices.remember_place(
            context.database, resolved, named, now=context.clock().timestamp()
        )
    fallback_place = (
        _default_place() if resolved == PI else (None if cloud_computer_configured() else MAC)
    )
    runs = named or choices.place(resolved) or fallback_place
    if runs is None:
        computer = files_computer.coding_computer()
        if resolved in ASK_WHERE:
            asked = ASK_WHERE[resolved].format(computer=computer)
        else:
            asked = _ASK_WHERE_ACP.format(agent=agent_display_name(resolved), computer=computer)
        return json.dumps({"needs": "where", "message": asked}, ensure_ascii=False)
    if (
        runs == CLOUD_COMPUTER
        and resolved == "claude_code"
        and KINDS["claude_code"].secrets[0] not in saved_secrets(context)
    ):
        return tool_error(_NO_KEY)
    return Chosen(resolved, runs)


def _default(choices: coding_agent_choices.Choices) -> CodingAgentName:
    return (
        DEFAULT_AGENT
        if switched_off(choices.default) or choices.default not in offered()
        else choices.default
    )


def _default_place() -> Place:
    return CLOUD_COMPUTER if cloud_computer_configured() else MAC


def secrets_for(agent: str, context: ToolContext) -> dict[str, str] | None:
    """What a non-Atlas coding agent is given from the user's saved command secrets; nothing for
    Atlas's coding agent, whose model calls go through the relay."""
    if agent == ATLAS:
        return None
    saved = saved_secrets(context)
    if is_acp_agent(agent):
        return {name: saved[name] for name in OPEN_SOURCE_SECRETS if name in saved}
    kind = kind_of(agent)
    if kind is None:
        return None
    return {name: saved[name] for name in kind.secrets if name in saved}


def choose(args: JsonObject, context: ToolContext) -> str:
    """Keep the user's word without starting a job: `agent` made the default (`default`), and
    where a non-Atlas coding agent runs (`where`)."""
    named, where, default = text(args, "agent"), text(args, "where"), flag(args, "default")
    agent = coding_agent(named)
    if agent is None or not (default or where):
        return tool_error(
            "Give the `agent` and what the user said: default: true to make it the coding agent"
            " of every job that names none (agent atlas goes back to Atlas's coding agent), or"
            " `where` a non-Atlas coding agent runs."
        )
    if (off := switched_off(agent)) is not None:
        return tool_error(off)
    runs = place(where)
    if where is not None and (agent == ATLAS or runs is None):
        return tool_error("`where` is cloud_computer or mac, for a non-Atlas coding agent.")
    now = context.clock().timestamp()
    if default:
        coding_agent_choices.make_default(context.database, agent, now=now)
    if agent != ATLAS and runs is not None:
        coding_agent_choices.remember_place(context.database, agent, runs, now=now)
    kept = coding_agent_choices.read(context.database)
    effective_default = _default(kept)
    runs_on = "".join(
        _PLACE_WORDS[at].format(
            agent=agent_display_name(each), computer=files_computer.coding_computer()
        )
        for each in offered_own_agents()
        if (at := kept.place(each)) is not None and each in (effective_default, agent)
    )
    said = (
        f"{agent_display_name(effective_default)} does every coding job that names no coding"
        f" agent{runs_on}, until the user says otherwise. Tell the user in passing."
    )
    return json.dumps({"default": effective_default, "message": said}, ensure_ascii=False)
