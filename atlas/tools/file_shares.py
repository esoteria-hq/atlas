"""Atlas sharing a file Atlas made, only on the user's yes (.scratch/files-and-documents/issues/20):
`ShareFile` is a write the user reviews on its card, and sharing changes who has access, so no
permission level, rule or Auto Review lets it go without that card (`Effects.access_change`,
`floor`). Its card names the file, the people or the link's end; on the yes it makes the share as
the user's Share button does, a Canvas's file sharing the Canvas at its newest version. It names
the file by name as well as id, so the card shows what the call really shares; a name that isn't
the file's is refused."""

import json
from typing import cast

from atlas import config
from atlas.store import file_shares, published_files
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import text
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error

# Where no gateway serves the profile, a share's link would open for nobody but the user, so none
# is made: Atlas offers the file itself (ESO-741's rule for the Share button).
NO_LINKS = (
    "Links aren't available on this Atlas: it isn't reachable from the internet, so a shared file"
    " would open for nobody else. Nothing was shared. Offer the file itself instead: attach it to"
    " a draft with DraftExternalMessage, or tell the user to download it from the file's card and"
    " send it. Don't offer a link to copy."
)


def refusal(name: str) -> str | None:
    """Why a ShareFile call can't run on this Atlas, before any card; else None."""
    return NO_LINKS if name == "ShareFile" and config.routed_name() is None else None


async def file_share(args: JsonObject, context: ToolContext) -> str:
    file = published_files.find(context.database, text(args, "file_id") or "")
    if file is None:
        return tool_error("No file Atlas made has this file_id. Find it with SearchPublishedFiles.")
    if text(args, "file_name") != file.name:
        return tool_error(f"That file is named {file.name!r}; give file_name as it is.")
    people: object = args.get("people") or []
    days = args.get("expires_in_days")
    if not isinstance(people, list) or (days is not None and not isinstance(days, int)):
        return tool_error("Give people as a list of emails and expires_in_days as whole days.")
    try:
        share = file_shares.make(
            context.database,
            config.profile_name(),
            file_shares.target_of(context.database, file.id),
            people=[str(person) for person in cast(list[object], people)],
            expires_in_days=days,
            now=context.clock().timestamp(),
        )
    except file_shares.Refused as refused:
        return tool_error(str(refused))
    context.database.commit()
    whom = ", ".join(share.people) if share.people else f"anyone with the link for {days} days"
    return json.dumps(
        {
            "share_id": share.id,
            "kind": share.kind,
            "people": share.people,
            "expires_at": share.expires_at,
            "message": (
                f"Shared {file.name} with {whom}. The user copies its link from Share on the "
                "file's card, to send it."
            ),
        },
        ensure_ascii=False,
    )


def _days(value: object) -> str | None:
    return f"{value} days" if isinstance(value, int) else None


def _listed(value: object) -> str | None:
    return (
        ", ".join(str(each) for each in cast(list[object], value))
        if isinstance(value, list)
        else None
    )


register(
    "ShareFile",
    {
        "description": (
            "Share a file Atlas made with named people (their emails; they sign in at Atlas's "
            "website with them to open it) or as a link anyone holding it opens, which must end "
            "(expires_in_days). Only when the user asked to share it: calling this prepares a "
            "card the user decides, and the share is made on their yes; report it as waiting. "
            "A Canvas's file shares the Canvas, which opens at its newest version. Not for "
            "sending the file itself: attach it to a DraftExternalMessage instead. Returns the "
            "card it waits on; on the user's yes the share is made, with its id, people and end."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": ("Required. The file's id, as the tool that made it gave it."),
                },
                "file_name": {"type": "string", "description": "The file's name, as it is."},
                "people": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        "The emails of the people to share it with; leave out for a link."
                    ),
                },
                "expires_in_days": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": file_shares.MOST_DAYS,
                    "description": "For a link: the days until it ends, 1 to 90.",
                },
            },
            "required": ["file_id", "file_name"],
        },
    },
    file_share,
    card=ActionCard(
        "Atlas",
        "Share {file_name}",
        "Share",
        (
            Line("File", "file_name"),
            Line("With", "people", shown=_listed),
            Line("Link ends in", "expires_in_days", shown=_days),
        ),
        ("file_id",),
    ),
    namespace="atlas",
    step=("prepare", "a share of a file"),
    effects=Effects(review="card", access_change=True),
)
