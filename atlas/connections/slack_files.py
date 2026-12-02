"""A file posted in Slack, in one connected workspace: which workspace a call means and how the
workspaces are named to the model, the file a Slack id or link names (`posted`: in the workspace
named or the link's, else the first whose `files.info` has it), what Slack says of it, and its
bytes, for the common reader to read as any other file's."""

import httpx

from atlas.connections.files import Unreadable
from atlas.connections.reach import NotConnected, Reach, named_by
from atlas.integrations import file_text
from atlas.integrations.errors import ProviderError
from atlas.integrations.slack_files import FileLink, SlackFile


class NotPosted(LookupError):
    """No workspace Atlas looked in has the file; the message says where it looked, for the
    model."""


def listed(reaches: list[Reach]) -> str:
    """The workspaces as the model reads them: `Acme (acme.slack.com)`, comma-separated."""
    return ", ".join(
        f"{r.connection.workspace_name} ({r.connection.workspace_address})" for r in reaches
    )


def in_workspace(reaches: list[Reach], workspace: str | None) -> list[Reach]:
    """The connected workspace called `workspace` (its name, its Slack address, that address's
    first part, or its line as `listed` writes it, `reach.named_by`); every one when it is None.
    Raises NotConnected."""
    if workspace is None:
        return reaches
    there = [
        reach
        for reach in reaches
        if named_by(
            reach,
            workspace,
            reach.connection.workspace_name,
            reach.connection.workspace_address,
            reach.connection.workspace_address.split(".")[0],
            listed([reach]),
        )
    ]
    if not there:
        raise NotConnected(
            f"No connected Slack workspace is called {workspace}. Connected: {listed(reaches)}."
        )
    return there


async def posted(
    connected: list[Reach], link: FileLink, workspace: str | None
) -> tuple[Reach, SlackFile]:
    """The file posted in Slack that `link` names, and the workspace it is in: the one
    `workspace` or the link names, else the first of `connected` whose files.info has it.
    Raises NotPosted saying why when none has it, and NotConnected."""
    reaches = in_workspace(connected, workspace)
    if link.address:
        reaches = [reach for reach in reaches if reach.connection.workspace_address == link.address]
        if not reaches:
            raise NotPosted(
                f"{link.address} isn't a connected Slack workspace. Connected: {listed(connected)}."
            )
    problems: list[str] = []
    for reach in reaches:
        try:
            found = await find(reach, link.file_id)
        except ProviderError as error:
            problems.append(f"{reach.connection.workspace_name}: {error}")
            continue
        except httpx.HTTPError:
            problems.append(f"{reach.connection.workspace_name}: Slack didn't answer.")
            continue
        if found is not None:
            return reach, found
    where = " or ".join(reach.connection.workspace_name for reach in reaches)
    missing = f"Slack has no file {link.file_id} in {where}, or the user can't see it."
    raise NotPosted(" ".join([missing, *problems]) if problems else missing)


async def find(reach: Reach, file_id: str) -> SlackFile | None:
    """The file, when it is in the workspace and the rep can see it. Raises ProviderError."""
    try:
        return await reach.slack().file(reach, file_id)
    except ProviderError as error:
        if error.kind == "not_found":
            return None
        raise


async def readable_content(reach: Reach, file: SlackFile) -> bytes:
    """The file's bytes, for the common reader. A file Slack only links to, or one Atlas can't
    read as text, is refused before anything is downloaded. Raises Unreadable and
    ProviderError."""
    if file.external:
        raise Unreadable(
            f"{file.name} is kept outside Slack, which holds only a link to it, so Atlas can't"
            " read it from Slack."
        )
    if file_text.readable(file.mime_type, file.name) is None:
        raise Unreadable(f"Atlas can't read {file.name} ({file.mime_type}) as text.")
    return await reach.slack().file_content(reach, file)
