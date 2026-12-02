"""Where a `CodingAgent` call goes, the cloud computer or the user's Mac, read without remembering
or starting anything: what the Auto Review gate asks before a launch or a follow-up runs, so it
reaches no integration (`auto_review_gate`, `coding_agent_choice`)."""

from atlas.coding_agent_kinds import MAC, place, users
from atlas.store import coding_agent_choices, coding_jobs
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext


def on_the_mac(args: JsonObject, context: ToolContext) -> bool:
    """Whether a launch goes to the user's Mac: where it says, else where the user's own coding
    agent it goes to runs."""
    named = place(text(args, "where"))
    if named is not None:
        return named == MAC
    choices = coding_agent_choices.read(context.database)
    own = users(text(args, "agent") or choices.default)
    return own is not None and choices.place(own) == MAC


def goes_to_the_mac(args: JsonObject, context: ToolContext) -> bool:
    """Whether a `CodingAgent` call reaches the user's Mac: a launch placed there, or any call on
    a job running there."""
    if args.get("action") == "launch":
        return on_the_mac(args, context)
    job = coding_jobs.find(context.database, text(args, "job_id") or "")
    return job is not None and job.place == MAC
