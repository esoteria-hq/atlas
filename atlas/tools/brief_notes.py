"""`UpdateBriefNotes`: which meetings get a pre- or post-meeting brief, and whether a write-up
updates the deal in the user's CRM (docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md),
at the user's word in their own conversation only (their chat, or their reply on a card). A
lasting change to what a brief says is the user's own version of its skill (UpdateSkill), not a
note: notes are retired and the ones kept moved into that version
(docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md). The tool keeps its name, which
older chats and cards call it by."""

import json

from atlas.store import brief_notes
from atlas.store.brief_notes import MEETING_BRIEFS
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error
from atlas.tools.skills import users_own_conversation

# What a call to change a brief's words is told: where that change goes now.
_ITS_OWN_SKILL = (
    "A lasting change to what a brief says is the user's own version of the brief's skill: load"
    " it with Skill (morning-brief, meeting-brief or meeting-write-up), change only what they"
    " asked, and save it with UpdateSkill."
)


def note(args: JsonObject, context: ToolContext) -> str:
    if context.task is None or context.task.parent_id or not users_own_conversation(context):
        return tool_error(
            "Change a brief only at the user's request in chat or their reply on a card."
        )
    action = args.get("action")
    try:
        if action == "list":
            return json.dumps(_listing(context))
        if action in ("add", "edit", "remove"):
            raise ValueError(_ITS_OWN_SKILL)
        if action == "set_meetings":
            brief = args.get("brief")
            which = args.get("meetings")
            if brief not in MEETING_BRIEFS or which not in ("all", "external"):
                raise ValueError(
                    "set_meetings takes brief pre or post and meetings all or external."
                )
            brief_notes.set_meetings(
                context.database, brief, which, now=context.clock().timestamp()
            )
            return json.dumps(
                {
                    **_listing(context),
                    "message": (
                        f"Saved: the user's {brief_notes.NAMES[brief]}s are now written for "
                        + (
                            "meetings with someone from outside their company only."
                            if which == "external"
                            else "every meeting."
                        )
                    ),
                }
            )
        if action == "set_crm":
            on = args.get("on")
            if not isinstance(on, bool):
                raise ValueError("set_crm takes on: true or false.")
            brief_notes.set_updates_crm(context.database, on, now=context.clock().timestamp())
            return json.dumps(
                {
                    **_listing(context),
                    "message": "Saved: the user's meeting write-ups "
                    + ("now update" if on else "no longer update")
                    + " the deal in their CRM.",
                }
            )
        raise ValueError("Choose list, set_meetings or set_crm.")
    except ValueError as error:
        return tool_error(str(error))


def _listing(context: ToolContext) -> JsonObject:
    return {
        "meetings": {b: brief_notes.meetings(context.database, b) for b in MEETING_BRIEFS},
        "write_up_updates_crm": brief_notes.updates_crm(context.database),
    }


register(
    "UpdateBriefNotes",
    {
        "description": (
            "Choose which meetings get a pre- or post-meeting brief, when the user asks: meetings"
            " external skips meetings where everyone is from the user's company (\"skip internal"
            " meetings\"), all briefs every meeting. Or, with set_crm, whether a meeting's"
            ' write-up updates the deal in the user\'s CRM ("stop updating my CRM after calls").'
            " Confirm in one line once saved. Not for a lasting change to what a brief says: that"
            " is the user's own version of the brief's skill, saved with UpdateSkill instead."
            " Returns which meetings get each brief and whether write-ups update the CRM."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["list", "set_meetings", "set_crm"],
                    "description": (
                        "Required. list to read the switches, set_meetings to choose which"
                        " meetings get a brief, set_crm to turn a write-up's CRM update on or off."
                    ),
                },
                "brief": {
                    "type": "string",
                    "enum": list(MEETING_BRIEFS),
                    "description": (
                        "For set_meetings: pre (before a meeting) or post (a meeting's write-up)."
                    ),
                },
                "meetings": {
                    "type": "string",
                    "enum": ["all", "external"],
                    "description": "For set_meetings: all meetings, or external ones only.",
                },
                "on": {
                    "type": "boolean",
                    "description": (
                        "For set_crm: true to have write-ups update the deal in the user's CRM,"
                        " false to have them change nothing there."
                    ),
                },
            },
            "required": ["action"],
        },
    },
    note,
    namespace="atlas",
    step=("choose", "which meetings get a brief"),
    effects=Effects(acts=True),
)
