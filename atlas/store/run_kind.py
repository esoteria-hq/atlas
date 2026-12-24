"""Run kinds and the run a decision reads."""

import sqlite3
from dataclasses import dataclass, field
from typing import Literal

from atlas.store import execution_cards, sessions, tasks
from atlas.store.execution_cards import Origin
from atlas.store.sessions import Source

type Trigger = Literal["chat", "compose", "job", "event", "round"]

DISCUSSIONS = frozenset({"discussion", "brief_discussion"})


type KindName = Literal[
    "chat",
    "direct_chat",
    "code",
    "compose",
    "routine_run",
    "routine_dry_run",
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
    "clone",
    "listenAudio",
    "proactiveResearcher",
    "codeExplorer",
    "unknown",
]


@dataclass(frozen=True)
class RunKind:
    name: KindName
    toolset: str
    # A Subagent's or background run's type (`tasks.subagent_type`); None for the rest.
    subagent_type: str | None = None
    subagent: bool = False
    # Atlas's own sealed jobs: only their own tools, no memory review or title, in no list of tasks.
    sealed: bool = False
    # The user's chat or their reply on a card or a brief: the only runs where a skill is saved or
    # reset.
    own_conversation: bool = False
    never_asks: bool = False
    drives_the_screen: bool = False
    # Only via SendToUser (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
    talks_through_send_to_user: bool = False
    round: bool = False
    users_chat: bool = False
    # A Round's work brings no cards (docs/adr/2026-10-19-atlas-does-rounds-not-routines.md).
    brings_cards: bool = True
    # Work Atlas started from what it noticed: it does what it may, then shows it.
    nobody_asked: bool = False

    @property
    def background(self) -> bool:
        return self.subagent_type is not None and not self.subagent


def _subagent(name: KindName) -> RunKind:
    return RunKind(name, "child", name, subagent=True, drives_the_screen=True)


KINDS: tuple[RunKind, ...] = (
    RunKind(
        "chat", "chat", own_conversation=True, talks_through_send_to_user=True, users_chat=True
    ),
    RunKind(
        "direct_chat",
        "direct_chat",
        own_conversation=True,
        talks_through_send_to_user=False,
        users_chat=True,
    ),
    RunKind(
        "code", "code", own_conversation=True, talks_through_send_to_user=False, users_chat=True
    ),
    RunKind("compose", "compose"),
    RunKind("routine_run", "routine", "routineRun"),
    RunKind("routine_dry_run", "routine_dry_run", never_asks=True),
    RunKind("open_item_check", "proactive", "openItemCheck", nobody_asked=True),
    RunKind("brief", "brief", "brief"),
    RunKind("wake_up", "wake_up", nobody_asked=True),
    RunKind("connection_assessment", "connection_assessment", never_asks=True),
    RunKind("first_discovery", "first_discovery", never_asks=True),
    RunKind("atlas_own", "proactive"),
    RunKind("round", "round", round=True, brings_cards=False),
    RunKind("tidy_up", "tidy_up", sealed=True, brings_cards=False),
    RunKind("coordinator", "coordinator", sealed=True),
    RunKind("rolodex_reading", "rolodex_reading", sealed=True),
    RunKind("rolodex_check", "rolodex_check", sealed=True),
    RunKind("financial", "financial", "financial", sealed=True),
    RunKind("discussion", "discussion", own_conversation=True),
    RunKind("brief_discussion", "brief_discussion", own_conversation=True),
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
            "clone",
            "listenAudio",
        )
    ),
    RunKind(
        "proactiveResearcher",
        "proactive_researcher",
        "proactiveResearcher",
        subagent=True,
        never_asks=True,
        drives_the_screen=False,
        brings_cards=False,
    ),
    RunKind(
        "codeExplorer",
        "child",
        "codeExplorer",
        subagent=True,
        drives_the_screen=False,
    ),
)
_TYPED = {kind.subagent_type: kind for kind in KINDS if kind.subagent_type is not None}
_BY_TOOLSET = {
    **{kind.toolset: kind for kind in reversed(KINDS) if kind.subagent_type is not None},
    **{kind.toolset: kind for kind in KINDS if kind.subagent_type is None},
    "child": _TYPED["executor"],
}


def kind_of(
    toolset: str | None, subagent_type: str | None = None, *, subagent: bool = False
) -> RunKind:
    """The kind of a run of `toolset`, of `subagent_type` when its task stores one, a Subagent's
    when `subagent`; a toolset no kind has is an unknown kind with none of the properties."""
    if subagent or toolset == "child":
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
    """The run a call belongs to, as a decision reads it. The default is a call outside any task: no
    one's request, nowhere."""

    trigger: Trigger | None = None
    # The root task's trigger; a Subagent's is the run that assigned it.
    root_trigger: Trigger | None = None
    started_by: Origin | None = None
    users_words: bool = False
    # The root task's session source; None for a session no longer stored.
    session: Source | None = None
    subagent: bool = False
    subagent_type: str | None = None
    toolset: str | None = None
    root_kind: RunKind = field(default_factory=lambda: _unknown(None))
    decided_card: bool = False

    @property
    def kind(self) -> RunKind:
        return kind_of(self.toolset, self.subagent_type, subagent=self.subagent)

    @property
    def round(self) -> bool:
        """A Round's own run; a Round's Subagent runs as a job, so it isn't one."""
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
        return self.session == "chat"

    @property
    def atlas_own(self) -> bool:
        """Work Atlas started itself, so no request of the user's covers an external effect it
        prepares."""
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
    """Whether the user's own words started `task`'s work, read from its root: their chat or Compose
    request, their discussion of a card, or the wake their press on a chat card starts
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
    """Whether `session_id` is pinned the tools of the user's own work, as `started_by_the_user`
    says of the work that first ran in it, or else of the run beginning now. Tools stay pinned per
    session for the prompt cache."""
    if (
        parent_id is None
        and toolset in {"chat", "direct_chat"}
        and database.execute(
            "SELECT 1 FROM teammates WHERE session_id=? AND deleted=0 LIMIT 1",
            (session_id,),
        ).fetchone()
        is not None
    ):
        return True
    first = tasks.first(database, session_id)
    if first is not None:
        return started_by_the_user(database, first)
    if parent_id is not None:
        parent = tasks.find(database, parent_id)
        return parent is not None and started_by_the_user(database, parent)
    return not from_atlas and _begun_by_the_user(trigger, toolset)


def _begun_by_the_user(trigger: str, toolset: str) -> bool:
    return trigger in {"chat", "compose"} or toolset in DISCUSSIONS


def _users_words(database: sqlite3.Connection, root: tasks.Task) -> bool:
    """Whether the user's words began `root`, the wake of their press on a chat card included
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
