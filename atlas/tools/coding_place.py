"""Where a `CodingAgent` call goes, the cloud computer or the user's Mac, read without remembering
or starting anything: what the Auto Review gate asks before a launch or a follow-up runs, so it
reaches no integration (`auto_review_gate`, `coding_agent_choice`)."""

from atlas import config
from atlas.coding_agent_kinds import ATLAS, DEFAULT_AGENT, MAC, place
from atlas.config_coding_agents import offered_coding_agents
from atlas.store import coding_agent_choices, coding_jobs
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext


def on_the_mac(args: JsonObject, context: ToolContext) -> bool:
    """Whether a launch goes to the user's Mac: where it says, else where the chosen coding agent
    runs, or the Mac when no cloud computer is configured."""
    named = place(text(args, "where"))
    if named is not None:
        return named == MAC
    choices = coding_agent_choices.read(context.database)
    offered = set(offered_coding_agents())
    default = choices.default if choices.default in offered else DEFAULT_AGENT
    target = text(args, "agent") or default
    if target != ATLAS and target in offered:
        remembered = choices.place(target)
        if remembered is not None:
            return remembered == MAC
    return not config.has_cloud_computer()


def goes_to_the_mac(args: JsonObject, context: ToolContext) -> bool:
    """Whether a `CodingAgent` call reaches the user's Mac: a launch placed there, or any call on
    a job running there."""
    if args.get("action") == "launch":
        return on_the_mac(args, context)
    job = coding_jobs.find(context.database, text(args, "job_id") or "")
    return job is not None and job.place == MAC
