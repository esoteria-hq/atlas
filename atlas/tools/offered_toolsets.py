"""The toolsets as a run is offered them (`OfferedToolsets`, which `toolsets.TOOLSETS` is)."""

from collections.abc import Iterator, MutableMapping

from atlas.browser_state import cloud_computer_tools
from atlas.store.run_kind import kind_of

# Toolsets imports this module, so these rules read the Subagents' tools when they are asked.
from atlas.tools import declarations, toolsets


def waits_on_the_user() -> frozenset[str]:
    """The tools a call of which may end the run waiting on the user, for an answer or a sign-in
    (they declare `waits_on`), asked once the tools have registered."""
    return declarations.tools_where(lambda tool: tool.lifecycle.waits_on is not None)


def never_asks() -> frozenset[str]:
    """What Atlas's first runs on a new connection (the kinds that never ask) leave out, so they
    never wait on the user: what may wait on them, and the Subagents."""
    return waits_on_the_user() | toolsets.SUBAGENT_TOOLS


DIRECT_CHAT_EXCLUDED = frozenset(
    {
        "SendToUser",
        "ReactToMessage",
        "UpdateStandingChecks",
        "UpdateLessons",
        "SetWritingFirst",
        "ManagePlaybook",
        "ReadRoutineSource",
        "GenerateBrief",
        "ReadBrief",
        "UpdateBriefNotes",
        "CodingAgent",
        "FetchConnectedActivity",
        "CreateTeammate",
        "UpdateTeammateProfile",
        "SendToTeammate",
        "AtlasCode",
        "TeammateOutcome",
    }
)

# The main agent can't drive the cloud computer's desktop
# (docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md).
LOOKS_AT_THE_SCREEN = frozenset(
    {
        "ReadPageElements",
        "Screenshot",
        "RecordScreen",
        "CaptureComputerAudio",
        "PublishScreenRecording",
    }
)


def drives_the_screen() -> frozenset[str]:
    """The tools that drive the cloud computer's browser and screen: every tool on it
    (`browser_state.cloud_computer_tools`, as the tools declare) but the looks, the private
    fills and Take over, asked once the tools have registered."""
    return (
        cloud_computer_tools()
        - LOOKS_AT_THE_SCREEN
        - {"FillVaultLogin", "FillSentValue", toolsets.BROWSER_ASK_USER}
    )


class OfferedToolsets(MutableMapping[str, tuple[str, ...]]):
    """The toolsets as a run is offered them: any run of a toolset whose kind doesn't drive the
    screen (a Subagent's, whose type's manifest gives the screen to computerUse alone, and a login
    card's sign-in do), Compose and the runs that never start a Subagent included, only looks, so
    the tools that drive the screen (`drives_the_screen`) are left out as its toolset is read; so
    are the tools that may wait on the user, from a kind that never asks (`never_asks`), and saving
    a skill (`toolsets.SAVES_SKILLS`), from any kind but the user's own conversation. Take over
    stays with the user's own conversation and the kinds that drive the screen
    (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md)."""

    def __init__(self, listed: dict[str, tuple[str, ...]]) -> None:
        self._listed = listed

    def __getitem__(self, toolset: str) -> tuple[str, ...]:
        tools, kind = self._listed[toolset], kind_of(toolset)
        left_out = frozenset[str]() if kind.drives_the_screen else drives_the_screen()
        if kind.never_asks:
            left_out |= never_asks()
        if not kind.own_conversation:
            left_out |= toolsets.SAVES_SKILLS
            if not kind.drives_the_screen:
                left_out |= {toolsets.BROWSER_ASK_USER}
        return tuple(tool for tool in tools if tool not in left_out)

    def __setitem__(self, toolset: str, tools: tuple[str, ...]) -> None:
        self._listed[toolset] = tools

    def __delitem__(self, toolset: str) -> None:
        del self._listed[toolset]

    def __iter__(self) -> Iterator[str]:
        return iter(self._listed)

    def __len__(self) -> int:
        return len(self._listed)
