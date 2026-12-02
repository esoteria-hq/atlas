"""`CodingAgent`'s actions that change only how Atlas keeps a job, never its work, Grok Bot's way:
`rename` (its title, used verbatim wherever it shows), `archive` and `unarchive` (kept from lists,
its pull request left open), and `watch` and `unwatch` (a chat told when a job it didn't launch
ends a run: once, or, with `confirm`, every later run too, the job then this chat's own)."""

import json

from atlas.store import coding_jobs
from atlas.tools.arguments import flag, text
from atlas.tools.coding_job_views import named, shown
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# Grok Bot's title limit on cursor.com.
_TITLE_CHARS = 200


def rename(args: JsonObject, context: ToolContext) -> str:
    job = named(args, context, acts=True)
    if isinstance(job, str):
        return job
    title = " ".join((text(args, "title") or "").split())
    if not title:
        return tool_error("Give the new `title`, used verbatim.")
    if len(title) > _TITLE_CHARS:
        return tool_error(f"A job's title is at most {_TITLE_CHARS} characters.")
    coding_jobs.retitle(context.database, job.job_id, title)
    again = coding_jobs.find(context.database, job.job_id)
    assert again is not None
    return json.dumps(
        {**shown(again, again.result), "message": f"Renamed it “{title}”; its card shows that."},
        ensure_ascii=False,
    )


def archive(args: JsonObject, context: ToolContext) -> str:
    """Archive an ended job: left out of lists until unarchived, its pull request left open."""
    job = named(args, context, acts=True)
    if isinstance(job, str):
        return job
    if not job.ended:
        return tool_error(
            "It is still working. Archive a job once it has ended; cancel it first only if the"
            " user wants it stopped."
        )
    coding_jobs.archived(context.database, job.job_id, at=context.clock().timestamp())
    return json.dumps(
        {
            "job_id": job.job_id,
            "archived": True,
            "message": "Archived. It's left out of lists (include_archived shows it), its pull"
            " request stays open, and no chat is told of it any more.",
        },
        ensure_ascii=False,
    )


def unarchive(args: JsonObject, context: ToolContext) -> str:
    job = named(args, context, acts=True)
    if isinstance(job, str):
        return job
    coding_jobs.archived(context.database, job.job_id, at=None)
    return json.dumps({"job_id": job.job_id, "archived": False}, ensure_ascii=False)


def watch(args: JsonObject, context: ToolContext) -> str:
    """Be told when a job this chat didn't launch ends its run; with `confirm`, adopt it, told of
    each later run and able to act on it as this chat's own."""
    job = named(args, context, acts=False)
    if isinstance(job, str):
        return job
    launched = coding_jobs.launched_here(context.database, job.job_id, context.session_id)
    if launched and not coding_jobs.watching(context.database, job.job_id, context.session_id):
        return tool_error(
            "This chat launched it, so you're woken when it ends already; don't watch it."
        )
    adopted = flag(args, "confirm")
    if job.ended and not adopted:
        said = "It has ended already, as shown; adopt it (confirm: true) to hear its later runs."
        return json.dumps({**shown(job, job.result), "message": said}, ensure_ascii=False)
    kept = coding_jobs.watch(
        context.database,
        job,
        context.session_id,
        adopted=adopted,
        now=context.clock().timestamp(),
    )
    if kept.adopted:
        said = (
            "Adopted: it's one of this chat's jobs now. You're woken when each of its runs ends,"
            " each naming who started it; unwatch, archive or delete stops that."
        )
    else:
        said = (
            "Watching: you're woken once, when its run going on ends. Observe only: it isn't this"
            " chat's job (confirm: true adopts it, only when the user asks)."
        )
    return json.dumps({**shown(job, job.result), "message": said}, ensure_ascii=False)


def unwatch(args: JsonObject, context: ToolContext) -> str:
    job_id = text(args, "job_id")
    if job_id is None:
        return tool_error("Give the job_id.")
    if not coding_jobs.unwatch(context.database, job_id, context.session_id):
        return tool_error(
            f"This chat doesn't watch coding job {job_id}. A job this chat launched wakes it when"
            " it ends until it is archived or deleted."
        )
    return json.dumps(
        {"job_id": job_id, "message": "No longer watching it; nothing more is told of it here."},
        ensure_ascii=False,
    )
