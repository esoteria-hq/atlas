"""A Subagent's system prompt: the opening and delivery lines, the rules on acting, the type's own
sections, who the user is and the time, then its type's further sections; then its session context,
the day it started and its assignment (`session_context`)."""

from collections.abc import Collection
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.browsing_place import where_atlas_browses
from atlas.harness import coordinator_prompt, session_context
from atlas.harness import subagent_prompt_text as text
from atlas.harness import subagent_type_text as types
from atlas.harness.computer_sections import ATLAS_CHROME
from atlas.harness.rep_time import CURRENT_TIME, conversation_started
from atlas.memory import continual_harness

_OWN_PROMPTS = {
    "watchVideo": types.WATCH_VIDEO,
    "videoReview": types.VIDEO_REVIEW,
    "listenAudio": types.LISTEN_AUDIO,
    "proactiveResearcher": types.PROACTIVE_RESEARCHER,
    "codeExplorer": types.CODE_EXPLORER,
}
_MEDIA_ONLY_TYPES = frozenset({"watchVideo", "videoReview", "listenAudio"})
_COORDINATOR_TYPES = frozenset({"coordinator", "coordinatorRound"})


def build(
    subagent_type: str,
    *,
    tool_names: Collection[str],
    assignment: str,
    started_at: datetime,
    zone: ZoneInfo | None,
    user_name: str | None,
    user_addresses: Collection[str] = (),
    readonly: bool = False,
    sections: Collection[str] = (),
    task_note: str = "",
    cloud_computer: bool = False,
    context: Collection[str] = (),
) -> str:
    """The frozen system prompt of a Subagent of `subagent_type`: the shared base, then `sections`
    (its type's own) and the Task note's rules, the same for every Subagent of its type; then its
    session context (`session_context`): the day it started, its own `context` (the user's memory,
    for a Coordinator) and its `assignment`."""
    names = frozenset(tool_names)
    user = text.user_line(user_name, user_addresses)
    time = text.time_section(
        zone.key if zone else None,
        utc_offset(started_at, zone),
        CURRENT_TIME,
        cloud_computer=cloud_computer,
    )
    own_context = [
        f"{conversation_started(started_at, zone)}.",
        *context,
        _harness_digest(subagent_type, assignment, started_at),
        assignment,
    ]
    if subagent_type in _COORDINATOR_TYPES:
        v2 = coordinator_prompt.build(subagent_type, names, user=user, time=time)
        parts = [*v2, *map(_v2_level, [*sections, task_note])]
        return session_context.appended(_joined(parts), own_context)
    about_the_user = [user, text.IDENTITY, time]
    if own := _OWN_PROMPTS.get(subagent_type):
        parts = [own, *sections, task_note, text.UNTRUSTED, *about_the_user]
        return session_context.appended(_joined(parts), own_context)
    opening = "\n".join(
        [
            text.OPENING.format(subagent_type=subagent_type),
            text.DELIVERY,
            _no_user(subagent_type),
            *(
                [text.PARALLEL_TOOLS]
                if names and subagent_type not in {"computerUse", "userComputerUse"}
                else []
            ),
            *([text.READONLY] if readonly else []),
        ]
    )
    drafts_here = "DraftExternalMessage" in names
    base = [
        opening,
        _irreversible(readonly) if subagent_type in {"executor", "clone"} else "",
        text.staying_safe(names, cloud_computer=cloud_computer) if names else "",
        text.no_drafts(names) if names and not drafts_here else "",
        *(
            types.user_computer_use(cloud_computer=cloud_computer)
            if subagent_type == "userComputerUse"
            else ()
        ),
        text.UNTRUSTED,
        text.STEERED,
        *about_the_user,
        *_computer(subagent_type, names, cloud_computer=cloud_computer),
        text.FILES_STAY if names & {"WriteDocument", "PublishFile"} else "",
        *(text.KNOWLEDGE_WORK if subagent_type == "knowledgeWork" else ()),
        types.USER_COMPUTER_USE_REPORT if subagent_type == "userComputerUse" else "",
    ]
    parts = [*base, *sections, task_note]
    return session_context.appended(_joined(parts), own_context)


def _harness_digest(subagent_type: str, assignment: str, started_at: datetime) -> str:
    if subagent_type in _MEDIA_ONLY_TYPES:
        return ""
    digest, _ = continual_harness.render_digest(query=assignment, now=started_at.timestamp())
    return digest


def _joined(parts: Collection[str]) -> str:
    return "\n\n".join(part for part in parts if part)


def _v2_level(section: str) -> str:
    return f"#{section}" if section.startswith("# ") else section


def _no_user(subagent_type: str) -> str:
    return text.NO_USER_AND_LIMITS if subagent_type in {"executor", "clone"} else text.NO_USER


def _irreversible(readonly: bool) -> str:
    return text.IRREVERSIBLE if readonly else f"{text.IRREVERSIBLE}\n{text.ORDINARY_EDITS}"


def _computer(
    subagent_type: str, names: frozenset[str], *, cloud_computer: bool
) -> tuple[str, ...]:
    if subagent_type == "computerUse":
        scripts = (
            "Use RunBrowserCode for repeated page work such as rows, links or pagination. "
            "Use FillBrowserForm for several fields. A script stops before a send. Use "
            "ClickElement to request the send through its normal check."
        )
        sections = (
            (*types.COMPUTER_USE, scripts) if "RunBrowserCode" in names else types.COMPUTER_USE
        )
        if where_atlas_browses() == "atlas_chrome":
            return (*sections, ATLAS_CHROME)
        return sections
    if names & {"Shell", "Read"}:
        if not cloud_computer:
            return (text.no_cloud_computer(names),)
        return (text.cloud_computer(names),)
    return ()


def utc_offset(started_at: datetime, zone: ZoneInfo | None) -> str:
    """The zone's offset from UTC when the prompt was built (UTC+8,
    UTC-4:30)."""
    if zone is None:
        return "UTC+0"
    delta = started_at.astimezone(zone).utcoffset()
    minutes = int(delta.total_seconds() // 60) if delta else 0
    sign = "-" if minutes < 0 else "+"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours}" + (f":{rest:02d}" if rest else "")
