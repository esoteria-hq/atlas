"""Which coding agent does a coding job, and where (`CodingAgent`): the one the launch names, else
the user's default (Atlas's coding agent unless they said "always use my Claude Code" or "always
use my Codex", `store.coding_agent_choices`). The user's own coding agent runs where they said the
first time Atlas asked in the chat, the cloud computer or their Mac; any coding agent runs on the
Mac when the launch says so (`coding_on_the_mac`). On the cloud computer Claude Code works only
with their Claude API key saved through the Secret request, never typed in the chat; Codex works
under the sign-in the user does there once (`sign_in`, the device sign-in in
`coding_agent_sign_in`) or an OpenAI API key saved the same way. A key, and the base address the
agent reads, go to the job as command secrets, no other of the user's (`coding_agent_kinds`), and
the model never sees them. On the Mac either works under the user's own
sign-in there. `choose` keeps the user's word without a job. The user's own coding agent works only
while config.yaml switches it on (`config_coding_agents`), each off until a legal OK for it
(docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md): every action that
would start, sign in or choose one switched off is refused (`switched_off`)."""

import json
from dataclasses import dataclass

from atlas import files_computer
from atlas.coding_agent_kinds import (
    ATLAS,
    CLOUD_COMPUTER,
    KINDS,
    MAC,
    USERS,
    CodingAgentName,
    Place,
    UsersAgent,
    coding_agent,
    place,
    users,
)
from atlas.config_coding_agents import users_coding_agents_on
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.store import coding_agent_choices
from atlas.tools.arguments import flag, text
from atlas.tools.cloud_computer_asks import saved_secrets
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# What the run is told to ask before the user's own coding agent takes its first job.
ASK_WHERE: dict[UsersAgent, str] = {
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
}
_PLACE_WORDS: dict[Place, str] = {
    "cloud_computer": "; the user's {agent} runs on the cloud computer",
    "mac": "; the user's {agent} runs on their {computer}",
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
    """Why the user's own `agent` takes no work while config.yaml has it switched off: for a job
    of it (`its_job`), why that job takes no more; None for Atlas's coding agent, and for one of
    the user's own switched on."""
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
    """The coding agents a job may go to now: Atlas's, and the user's own switched on."""
    return (ATLAS, *users_coding_agents_on())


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
    """The coding agent and place a launch goes to; else what the run is told instead: to ask
    where the user's own runs, to ask for their key, or why it can't run. A `where` named for the
    user's own coding agent is the user's word and is remembered; one switched off is refused, and
    a default kept while it was on is Atlas's coding agent until it is on again."""
    choices = coding_agent_choices.read(context.database)
    agent, where = text(args, "agent") or _default(choices), text(args, "where")
    named = place(where)
    if where is not None and named is None:
        return tool_error("`where` is cloud_computer or mac.")
    if agent == ATLAS:
        return Chosen(ATLAS, named or _default_place())
    own = users(agent)
    if own is None:
        return tool_error(agent_is())
    if (off := switched_off(own)) is not None:
        return tool_error(off)
    if named is not None:
        coding_agent_choices.remember_place(
            context.database, own, named, now=context.clock().timestamp()
        )
    runs = named or choices.place(own) or (None if cloud_computer_configured() else MAC)
    if runs is None:
        asked = ASK_WHERE[own].format(computer=files_computer.coding_computer())
        return json.dumps({"needs": "where", "message": asked}, ensure_ascii=False)
    kind = KINDS[own]
    if (
        runs == CLOUD_COMPUTER
        and not kind.signs_in
        and kind.secrets[0] not in saved_secrets(context)
    ):
        return tool_error(_NO_KEY)
    return Chosen(own, runs)


def _default(choices: coding_agent_choices.Choices) -> CodingAgentName:
    """The coding agent of a job that names none: the user's default while it is on."""
    return ATLAS if switched_off(choices.default) else choices.default


def _default_place() -> Place:
    """Where a job runs when nobody said: the cloud computer, else, on a profile with none, the
    user's Mac."""
    return CLOUD_COMPUTER if cloud_computer_configured() else MAC


def secrets_for(agent: str, context: ToolContext) -> dict[str, str] | None:
    """What the user's own coding agent is given: those of their command secrets it reads
    (`coding_agent_kinds`); nothing for Atlas's coding agent, whose model calls go through the
    relay."""
    own = users(agent)
    if own is None:
        return None
    saved = saved_secrets(context)
    return {name: saved[name] for name in KINDS[own].secrets if name in saved}


def choose(args: JsonObject, context: ToolContext) -> str:
    """Keep the user's word without starting a job: `agent` made the default (`default`), and
    where the user's own runs (`where`)."""
    named, where, default = text(args, "agent"), text(args, "where"), flag(args, "default")
    agent = coding_agent(named)
    if agent is None or not (default or where):
        return tool_error(
            "Give the `agent` and what the user said: default: true to make it the coding agent"
            " of every job that names none (agent atlas goes back to Atlas's coding agent), or"
            " `where` their own coding agent runs."
        )
    if (off := switched_off(agent)) is not None:
        return tool_error(off)
    own, runs = users(agent), place(where)
    if where is not None and (own is None or runs is None):
        return tool_error("`where` is cloud_computer or mac, for the user's own coding agent.")
    now = context.clock().timestamp()
    if default:
        coding_agent_choices.make_default(context.database, agent, now=now)
    if own is not None and runs is not None:
        coding_agent_choices.remember_place(context.database, own, runs, now=now)
    kept = coding_agent_choices.read(context.database)
    default = _default(kept)
    runs_on = "".join(
        _PLACE_WORDS[at].format(agent=KINDS[each].name, computer=files_computer.coding_computer())
        for each in USERS
        if (at := kept.place(each)) is not None and each in (default, agent)
    )
    said = (
        f"{KINDS[default].name} does every coding job that names no coding agent{runs_on},"
        " until the user says otherwise. Tell the user in passing."
    )
    return json.dumps({"default": default, "message": said}, ensure_ascii=False)
