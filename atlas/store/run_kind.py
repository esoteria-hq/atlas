"""Run kinds and the run a decision reads. A run kind (`RunKind`, one row of `KINDS`) is what kind
of run a task is, a chat, a routine's run, a Wake-up, a Subagent of a type, with the toolset its
tasks store and the properties every reader asks of it (sealed, the user's own conversation, never
asks, drives the screen), resolved from what a task stores (`kind_of`), so nothing infers them from
tool names or prompt text (.scratch/run-kinds/spec.md). The run (`Run`) is one task's facts: who
started it, where it runs, whether it is a Round or a Subagent's and whether it carries out a card
the user decided, built once from its task and its root task (`of`), with its kind
(.scratch/action-decision/spec.md). Also whether the user's own words started a task's work
(`started_by_the_user`), which the run's memory saves follow."""

import sqlite3
from dataclasses import dataclass, field
from typing import Literal

from atlas.store import execution_cards, sessions, tasks
from atlas.store.execution_cards import Origin
from atlas.store.sessions import Source

type Trigger = Literal["chat", "compose", "job", "event", "round"]

# The toolsets of the user's own discussion of a card or a brief (`executions.ask`).
DISCUSSIONS = frozenset({"discussion", "brief_discussion"})


type KindName = Literal[
    "chat",
    "compose",
    "routine_run",
    "open_item_check",
    "brief",
    "wake_up",
    "connection_assessment",
    "first_discovery",
    "atlas_own",
    "round",
    "tidy_up",
    "coordinator",
    "rolodex_reading",
    "rolodex_check",
    "financial",
    "discussion",
    "brief_discussion",
    "sign_in",
    "executor",
    "knowledgeWork",
    "computerUse",
    "userComputerUse",
    "watchVideo",
    "videoReview",
    "unknown",
]


@dataclass(frozen=True)
class RunKind:
    """One kind of run: the toolset its tasks store, the type they store when it has one, and what
    every run of it is. The tools themselves are the toolset's (`tools.toolsets`), offered as these
    properties say (`tools.offered_toolsets`)."""

    name: KindName
    # The toolset its tasks store (`tasks.toolset`), which names the tools it is offered.
    toolset: str
    # The type its tasks store (`tasks.subagent_type`): a Subagent's, or a background run's
    # (a routine's run, an Open item's check, a brief's run, financial research); None for the rest.
    subagent_type: str | None = None
    # A Subagent's run, which a Task call started; its tasks have a parent.
    subagent: bool = False
    # Uses its own tools alone (dispatch refuses the rest), has no memory reviewed or title made,
    # and shows in no list of tasks: Atlas's own sealed jobs.
    sealed: bool = False
    # The user's own conversation, their chat or their reply on a card or a brief, the only runs
    # where a skill is saved or reset (`tools.toolsets.SAVES_SKILLS`).
    own_conversation: bool = False
    # Never waits on the user: Atlas's first runs on a new connection leave out every tool that may
    # (`offered_toolsets.never_asks`).
    never_asks: bool = False
    # Drives the cloud computer's browser and screen; every other run only looks at them
    # (`offered_toolsets.drives_the_screen`).
    drives_the_screen: bool = False
    # Talks to the user only through SendToUser, and reads the chat's own prompt: the user's chat
    # (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
    talks_through_send_to_user: bool = False
    # A Round, the Coordinator's hourly triage.
    round: bool = False
    # The user's chat itself, where they are there to confirm what Atlas does on their computer.
    users_chat: bool = False
    # Brings the user cards; a Round's work and the tidy-up's, their Subagents' included, bring none
    # (docs/adr/2026-10-19-atlas-does-rounds-not-routines.md): each leaves what needs the user to
    # its Open item's check.
    brings_cards: bool = True
    # Work Atlas started itself from what it noticed, which nobody asked for: it does what it is
    # allowed to and then shows it, and reads its own Autonomy (`nobody_asked_sections`).
    nobody_asked: bool = False

    @property
    def background(self) -> bool:
        """A background run of a type of its own (a routine's run, an Open item's check, a brief's,
        financial research), a Subagent reporting to the Coordinator though no Task started it."""
        return self.subagent_type is not None and not self.subagent


def _subagent(name: KindName) -> RunKind:
    # Every Subagent starts from the child toolset, whose type's manifest narrows it.
    return RunKind(name, "child", name, subagent=True, drives_the_screen=True)


KINDS: tuple[RunKind, ...] = (
    RunKind(
        "chat", "chat", own_conversation=True, talks_through_send_to_user=True, users_chat=True
    ),
    RunKind("compose", "compose"),
    RunKind("routine_run", "routine", "routineRun"),
    RunKind("open_item_check", "proactive", "openItemCheck", nobody_asked=True),
    RunKind("brief", "brief", "brief"),
    RunKind("wake_up", "wake_up", nobody_asked=True),
    RunKind("connection_assessment", "connection_assessment", never_asks=True),
    RunKind("first_discovery", "first_discovery", never_asks=True),
    # A stuck card's follow-up, a retired source's notice, a stuck connection's card and an Open
    # item's check carried on with news.
    RunKind("atlas_own", "proactive"),
    RunKind("round", "round", round=True, brings_cards=False),
    # The hourly tidy-up, the settle before new cards ring and the one-time Open items cleanup:
    # their surface says which.
    RunKind("tidy_up", "tidy_up", sealed=True, brings_cards=False),
    RunKind("coordinator", "coordinator", sealed=True),
    RunKind("rolodex_reading", "rolodex_reading", sealed=True),
    # A reading's check, over its held copy before it lands (`api.rolodex_checks`).
    RunKind("rolodex_check", "rolodex_check", sealed=True),
    RunKind("financial", "financial", "financial", sealed=True),
    RunKind("discussion", "discussion", own_conversation=True),
    RunKind("brief_discussion", "brief_discussion", own_conversation=True),
    # A login card's own sign-in presses the page's buttons itself.
    RunKind("sign_in", "sign_in", drives_the_screen=True),
    *(
        _subagent(name)
        for name in (
            "executor",
            "knowledgeWork",
            "computerUse",
            "userComputerUse",
            "watchVideo",
            "videoReview",
        )
    ),
)
_TYPED = {kind.subagent_type: kind for kind in KINDS if kind.subagent_type is not None}
# A toolset alone names its untyped kind, else the one typed kind that has it (a resumed run of a
# type passes only its toolset); "child" names the executor, the type of a Subagent unnamed.
_BY_TOOLSET = {
    **{kind.toolset: kind for kind in reversed(KINDS) if kind.subagent_type is not None},
    **{kind.toolset: kind for kind in KINDS if kind.subagent_type is None},
    "child": _TYPED["executor"],
}


def kind_of(
    toolset: str | None, subagent_type: str | None = None, *, subagent: bool = False
) -> RunKind:
    """The kind of a run of `toolset`, of `subagent_type` when its task stores one, a Subagent's
    when `subagent` (its task has a parent): its type's, an executor when unnamed. A toolset no
    kind has is an unknown kind with none of the properties."""
    if subagent or toolset == "child":
        # A type no row names (one no longer offered) is still a Subagent's, of that type.
        return _TYPED.get(subagent_type or "executor") or RunKind(
            "unknown", "child", subagent_type, subagent=True, drives_the_screen=True
        )
    typed = _TYPED.get(subagent_type) if subagent_type else None
    if typed is not None and not typed.subagent:
        return typed
    return _BY_TOOLSET.get(toolset or "") or _unknown(toolset)


def _unknown(toolset: str | None) -> RunKind:
    return RunKind("unknown", toolset or "")


@dataclass(frozen=True)
class Run:
    """The run a call belongs to, as a decision reads it. The default is a call outside any task
    (a reviewed card's run at the desk, a canvas refresh): no one's request, nowhere."""

    # What started this task's run: the user's chat or Compose request, a job (a routine's run,
    # a discussion of a card, any Subagent's run), a Wake-up ("event") or a Round.
    trigger: Trigger | None = None
    # What started its root task's run, the same way; a Subagent's is the run that assigned it.
    root_trigger: Trigger | None = None
    # Whose work its root task is (`execution_cards.origin`): the user's request, a routine's
    # run, a check continuing other work, or Atlas's own work.
    started_by: Origin | None = None
    # Whether the user's own chat or Compose words, or their discussion of a card, started its
    # root's work (`started_by_the_user`).
    users_words: bool = False
    # What its root task's session is (`sessions.sources`): the user's chat, Compose, or a job's,
    # a Wake-up's or a Round's; None for a session no longer stored.
    session: Source | None = None
    # Whether it is a Subagent's run, and the Subagent's type (`subagent_types`).
    subagent: bool = False
    subagent_type: str | None = None
    # The tools its task runs with (`toolsets`), which a sealed run (financial research, a
    # Rolodex reading, the tidy-up) keeps to.
    toolset: str | None = None
    # The kind of run its root task is (`kind_of`): a Subagent's is the run that assigned it.
    root_kind: RunKind = field(default_factory=lambda: _unknown(None))
    # Whether the call carries out a card the user decided (`action_review.execute`).
    decided_card: bool = False

    @property
    def kind(self) -> RunKind:
        """The kind of run this is (`kind_of`), from its task's toolset, type and parent."""
        return kind_of(self.toolset, self.subagent_type, subagent=self.subagent)

    @property
    def round(self) -> bool:
        """A Round's own run. A Round's Subagent runs as a job (`delegation`), so it isn't one."""
        return self.trigger == "round"

    @property
    def in_a_round(self) -> bool:
        """Work a Round started: the Round's own run, or a Subagent of it at any depth."""
        return self.root_trigger == "round"

    @property
    def in_compose(self) -> bool:
        """Work a Compose press started: its own run, or a Subagent of it at any depth."""
        return self.root_trigger == "compose"

    @property
    def in_chat(self) -> bool:
        """Work whose root runs in the user's chat, where its cards reach them as they work."""
        return self.session == "chat"

    @property
    def atlas_own(self) -> bool:
        """Work Atlas started itself (`execution_cards.atlas_initiated`), so no request of the
        user's covers an external effect it prepares."""
        return self.started_by == "atlas_initiated"


def of(database: sqlite3.Connection, task: tasks.Task | None, *, decided_card: bool) -> Run:
    """The run of `task`, read from it and its root task; outside any task, the default with
    `decided_card` alone."""
    if task is None:
        return Run(decided_card=decided_card)
    root = tasks.root(database, task)
    return Run(
        trigger=task.trigger,
        root_trigger=root.trigger,
        started_by=execution_cards.origin(database, root.id).origin,
        users_words=_users_words(database, root),
        session=sessions.sources(database, [root.session_id]).get(root.session_id),
        subagent=task.parent_id is not None,
        subagent_type=task.subagent_type,
        toolset=task.toolset,
        root_kind=kind_of(root.toolset, root.subagent_type, subagent=root.parent_id is not None),
        decided_card=decided_card,
    )


def started_by_the_user(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether the user's own words started `task`'s work, read from its root (a Subagent's is
    its parent's): their chat or Compose request, their discussion of a card, or the wake their
    press on a chat card starts. Work started on
    other people's text (a wake-up, a check, a round, a routine's run, news Atlas carries into a
    chat's work) is not, so its memory saves wait in Heard, not yet kept
    (docs/adr/2026-10-30-who-may-change-memory.md)."""
    return _users_words(database, tasks.root(database, task))


def pinned_for_the_user(
    database: sqlite3.Connection,
    session_id: str,
    *,
    trigger: str,
    toolset: str,
    parent_id: str | None,
    from_atlas: bool,
) -> bool:
    """Whether `session_id` is pinned the tools of the user's own work (`registry.definitions`,
    `users_own`), as `started_by_the_user` says of the work that first ran in it, or, before any
    has, of the run beginning now: a Subagent's by its parent's root, any other by its trigger,
    toolset and words. Tools stay pinned per session for the prompt cache, so a run Atlas wakes in
    the user's chat keeps the chat's tools, and the tools refuse it what isn't its own."""
    first = tasks.first(database, session_id)
    if first is not None:
        return started_by_the_user(database, first)
    if parent_id is not None:
        parent = tasks.find(database, parent_id)
        return parent is not None and started_by_the_user(database, parent)
    return not from_atlas and _begun_by_the_user(trigger, toolset)


def _begun_by_the_user(trigger: str, toolset: str) -> bool:
    # A discussion is told by its toolset: its follow-up row is written after its run begins.
    return trigger in {"chat", "compose"} or toolset in DISCUSSIONS


def _users_words(database: sqlite3.Connection, root: tasks.Task) -> bool:
    """Whether the user's words began `root`: their own message, or the hidden wake their press
    on a chat card starts (`api.chat_wakes`), which carries their ask on
    (docs/adr/2026-11-16-a-press-on-a-chat-card-carries-the-users-own-run-on.md)."""
    if not _begun_by_the_user(root.trigger, root.toolset):
        return False
    atlas_words = database.execute(
        "SELECT 1 FROM messages m WHERE m.id=? AND json_extract(m.display_metadata,'$.from_atlas')"
        " AND NOT (COALESCE(json_extract(m.display_metadata,'$.hidden'),0) AND EXISTS"
        " (SELECT 1 FROM approvals a WHERE a.reported_in=m.id AND a.decided_by IS NOT NULL))",
        (root.message_id,),
    ).fetchone()
    return atlas_words is None
