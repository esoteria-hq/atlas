"""The toolsets as a run is offered them (`OfferedToolsets`, which `toolsets.TOOLSETS` is): each
listed toolset less, as it is read, the tools that drive the cloud computer's screen and, for the
runs that never ask, the tools that may wait on the user, both as the tools declare where they
register and as the toolset's run kind says (`run_kind.RunKind`), and from every run but the
user's own conversation, saving a skill and, unless the run drives the screen, Take over. Read
at call time, once
registration has finished, never at import."""

from collections.abc import Iterator, MutableMapping

from atlas.browser_state import cloud_computer_tools
from atlas.store.run_kind import kind_of

# The registry and toolsets import this module, so these rules read the tools' declarations and
# the Subagents' tools when they are asked.
from atlas.tools import registry, toolsets


def waits_on_the_user() -> frozenset[str]:
    """The tools a call of which may end the run waiting on the user, for an answer or a sign-in
    (they declare `waits_on`), asked once the tools have registered."""
    return registry.tools_where(lambda tool: tool.waits_on is not None)


def never_asks() -> frozenset[str]:
    """What Atlas's first runs on a new connection (the kinds that never ask) leave out, so they
    never wait on the user: what may wait on them, and the Subagents."""
    # The Subagents' tools: these runs start no helpers, since a Subagent could ask for the run.
    return waits_on_the_user() | toolsets.SUBAGENT_TOOLS


# Driving the cloud computer's browser and screen, which is a computerUse Subagent's alone, as
# Grok Bot's main agent "cannot click, type, or scroll" its desktop
# (docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md): the element tools and
# Computer. Every other run keeps a read-only look at the page (whose numbered elements its Vault
# and Secure Form fills name) and at the Screen (`Screenshot`), and recording a demo of it. The
# engine's private Vault fill and fill of a value the user sent stay with the user's current chat,
# like its Secure Form and emailed-code fill. Handing the user the screen (Take over) is no tool
# that drives it: `OfferedToolsets` says which runs keep it.
LOOKS_AT_THE_SCREEN = frozenset(
    {"ReadPageElements", "Screenshot", "RecordScreen", "PublishScreenRecording"}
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
    are the tools that may wait on the user, from a kind that never asks (`never_asks`), and
    saving a skill (`toolsets.SAVES_SKILLS`), from any kind but the user's own conversation.
    Take over (`toolsets.BROWSER_ASK_USER`) is kept only by the user's own conversation (the chat,
    a card's or a brief's discussion), as Grok Bot's main agent alone holds `request_box_help`,
    and by the kinds that drive the screen: a login card's sign-in, which the user's Continue
    started, and the Subagents' toolset, whose types' manifests all withhold it. Compose answers
    within one press and work nobody watches leaves a login card, so neither has it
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
