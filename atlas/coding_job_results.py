"""How a coding job stands, in the one shape its driver reports it (`integrations.coding_agents`),
the store keeps it (`store.coding_jobs`, read back by `from_kept`) and its run is told it
(`harness.coding_job_news`), and how a job on the user's Mac said it stands (`from_the_mac`). A
leaf: it imports nothing of Atlas but the coding agents' own leaf (`coding_agent_kinds`)."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from atlas import files_computer
from atlas.coding_agent_kinds import AGENT_NAMES, acp_slug

ENDED = frozenset({"done", "failed", "stopped", "unknown"})
# How a coding agent's summary marks the question it ends its turn on, for the user to answer.
QUESTION_MARK = "Question for the user:"
# The most screenshots and recordings a job's end lists.
MOST_ARTIFACTS = 12
_VIDEOS = (".mp4", ".mov", ".webm", ".m4v", ".mkv", ".avi")
# What every job's brief says of what it shows and its summary, wherever it runs.
SHOW_IT_AND_SUM_UP = (
    " When the change shows on a screen, save screenshots (png) or a short recording (mp4 or"
    " webm) of it working in atlas-artifacts/ in the repository, which git leaves out of your"
    " commits. End with a short summary: what was wrong, what you changed, and how you checked"
    " it, naming each file you saved in atlas-artifacts/: Atlas shows those to the user."
)
# What every job's brief says of a question for the user, wherever it runs.
ASK_THE_USER = (
    " Nobody answers questions while you work. When a decision only the user can make blocks you,"
    f" stop there and end your turn with your summary, its last line `{QUESTION_MARK} <the"
    " question>`; Atlas asks them and sends you their answer."
)


@dataclass(frozen=True)
class Changes:
    """What a job changed since it started, as git counts it: lines added and removed, and files
    changed."""

    added: int
    removed: int
    files: int


@dataclass(frozen=True)
class Artifact:
    """A screenshot or recording a job saved, where it is on the machine it ran on: an image or a
    video, and its size (0 when unknown)."""

    path: str
    kind: str = "image"
    bytes: int = 0


def artifact_of(said: object) -> Artifact | None:
    """An artifact as a receipt, the Mac or an older kept end says it: its path alone, or its
    path, kind and size."""
    if isinstance(said, str):
        kind = "video" if said.lower().endswith(_VIDEOS) else "image"
        return Artifact(said, kind)
    if isinstance(said, Mapping):
        each = cast(Mapping[str, Any], said)
        if isinstance(path := each.get("path"), str):
            return Artifact(path, str(each.get("kind") or "image"), int(each.get("bytes") or 0))
    return None


def changes_of(said: object) -> Changes | None:
    """Change counts as a receipt or the Mac says them; None when it says none."""
    if not isinstance(said, Mapping):
        return None
    each = cast(Mapping[str, Any], said)
    try:
        return Changes(int(each["added"]), int(each["removed"]), int(each["files"]))
    except (KeyError, TypeError, ValueError):
        return None


def question_in(summary: str) -> str | None:
    """The question a coding agent's summary ends its turn on, when it marks one."""
    at = summary.rfind(QUESTION_MARK)
    if at < 0:
        return None
    asked = summary[at + len(QUESTION_MARK) :].strip()
    return asked or None


@dataclass(frozen=True)
class Result:
    """How a coding job stands, as its coding agent reports it: its state, its branch, the commits
    it made there (oldest first), its own summary of its last turn, why it failed, its pull
    request's address (`pr_url`) or why nothing was pushed (`not_pushed`), where its transcript and
    artifacts are on the machine it ran on, and what it changed (`changes`)."""

    state: str
    branch: str | None = None
    commits: tuple[tuple[str, str], ...] = ()
    summary: str = ""
    error: str | None = None
    pr_url: str | None = None
    not_pushed: str | None = None
    pushed_users_commits: int = 0
    transcript: str | None = None
    artifacts: tuple[Artifact, ...] = ()
    changes: Changes | None = None

    @property
    def ended(self) -> bool:
        return self.state in ENDED

    @property
    def question(self) -> str | None:
        """The question for the user the coding agent ended its turn on, once it ended."""
        return question_in(self.summary) if self.ended else None


_ON_THE_MAC = {
    "not_installed": "{agent} isn't installed on the user's {computer}",
    "not_signed_in": (
        "{agent} isn't signed in on the user's {computer} (the user signs it in once there,"
        " running `{sign_in}` in Terminal)"
    ),
    "bad_key": (
        "{agent}'s API key was refused on the user's {computer} (the key in their own shell there)"
    ),
}
# The command that signs each coding agent in on a computer.
_SIGN_IN = {"claude_code": "claude", "codex": "codex login", "pi": "pi"}
_TELL = ". Tell the user so plainly, and offer to "
_TELL_MARK = ". Tell the user so plainly"
_ON_THE_CLOUD_COMPUTER = (
    "run the job on the cloud computer instead (launch again with where: cloud_computer) or to "
)
_TO_ATLAS = "hand it to Atlas's coding agent (with agent atlas)"
_SAID_PREFIX = re.compile(r"^(?:It|[A-Za-z0-9][A-Za-z0-9 _.-]*) said:\s*")
_SECOND_PERSON: tuple[tuple[str, str], ...] = (
    ("(the user signs it in once there, running ", "(sign in once there by running "),
    ("(the key in their own shell there)", "(check the key in your shell)"),
    ("the user's ", "your "),
    ("The user's ", "Your "),
)


def user_error(error: str) -> str:
    """A stored coding-job error put in plain, second-person words for the user, with the
    model-directed guidance stripped while keeping any underlying agent detail."""
    reason, sep, rest = error.partition(_TELL_MARK)
    if not sep:
        return error
    for old, new in _SECOND_PERSON:
        reason = reason.replace(old, new)
    reason = reason.rstrip().rstrip(".") + "."
    _, _, after = rest.partition(".")
    detail = _SAID_PREFIX.sub("", after.strip())
    return f"{reason} {detail}" if detail else reason


def from_the_mac(agent: str, said: Mapping[str, Any], *, cloud_computer: bool) -> Result:
    """How a coding job stands as the user's Mac said it (`CodingJobOnTheMac`), its trouble put in
    words that offer Atlas's coding agent, and the cloud computer when the profile has one."""
    error = said.get("error")
    trouble = said.get("trouble")
    if isinstance(trouble, str) and trouble in _ON_THE_MAC:
        slug = acp_slug(agent)
        name = AGENT_NAMES.get(agent) or (slug if slug is not None else "The coding agent")
        why = f" It said: {error}" if error else ""
        told = _ON_THE_MAC[trouble].format(
            agent=name,
            sign_in=_SIGN_IN.get(agent, slug or agent),
            computer=files_computer.coding_computer(),
        )
        offer = (_ON_THE_CLOUD_COMPUTER if cloud_computer else "") + _TO_ATLAS
        error = told + _TELL + offer + "." + why
    commits = cast(list[Mapping[str, Any]], said.get("commits") or [])
    return Result(
        state=str(said["state"]),
        branch=said.get("branch"),
        commits=tuple((str(each["sha"]), str(each["subject"])) for each in commits),
        summary=str(said.get("summary") or ""),
        error=error,
        pr_url=said.get("pr_url"),
        not_pushed=said.get("not_pushed"),
        pushed_users_commits=int(said.get("pushed_users_commits") or 0),
        transcript=said.get("transcript"),
        artifacts=tuple(
            each
            for each in map(artifact_of, cast(list[object], said.get("artifacts") or []))
            if each is not None
        )[:MOST_ARTIFACTS],
        changes=changes_of(said.get("changes")),
    )


def from_kept(outcome: str | None) -> Result | None:
    """How a job ended as the store keeps it (its `outcome`, JSON), or None while it works."""
    if outcome is None:
        return None
    kept = cast(dict[str, Any], json.loads(outcome))
    commits = cast(list[list[str]], kept.get("commits") or [])
    return Result(
        state=str(kept["state"]),
        branch=kept.get("branch"),
        commits=tuple((sha, subject) for sha, subject in commits),
        summary=str(kept.get("summary") or ""),
        error=kept.get("error"),
        pr_url=kept.get("pr_url"),
        not_pushed=kept.get("not_pushed"),
        pushed_users_commits=int(kept.get("pushed_users_commits") or 0),
        transcript=kept.get("transcript"),
        artifacts=tuple(
            each
            for each in map(artifact_of, cast(list[object], kept.get("artifacts") or []))
            if each is not None
        ),
        changes=changes_of(kept.get("changes")),
    )
