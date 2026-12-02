"""The coding agents Atlas hands repository work to, one driver each behind one interface (start,
status, transcript, its dump to a file, reply, cancel and the result a receipt reports; images and
files handed over on a start or a reply), so the coding job is handled
the same way whoever does the coding (`.scratch/coding-agents/spec.md`, Drivers). Atlas's coding
agent is the first: OpenCode on the cloud computer through its coding routes
(`cloud_computer_coding`), its model calls going to the engine's model relay. The user's own
Claude Code and Codex run there too (`UsersCodingAgent`), Claude Code under the user's Claude API
key from their command secrets, Codex under the sign-in kept on the machine or an OpenAI API key
among those secrets, their model calls their provider's; their trouble (not installed, not signed
in, a refused key) reaches the run in words offering Atlas's coding agent."""

from dataclasses import dataclass, replace
from typing import Any, Protocol

from atlas import config
from atlas.coding_agent_kinds import ATLAS, KINDS, UsersAgent, users
from atlas.coding_job_results import Artifact, Changes, Result
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_coding import (
    Attachments,
    CodingDump,
    CodingJobReceipt,
    CodingJobs,
    ModelRelay,
    ReplyMode,
    TakenFrom,
)
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.route_broker import NotRouted, RouteBroker


@dataclass(frozen=True)
class Launch:
    """A job to start: its id, the repository it works in on the machine it runs on, the task as
    the coding agent is told it, its job's own instructions (`brief`), the Work branch it commits
    to, and the model relay its model calls go to (Atlas's coding agent's; none for the user's
    own)."""

    job_id: str
    directory: str
    prompt: str
    brief: str
    work_branch: str | None
    relay: ModelRelay | None
    attachments: Attachments = Attachments()
    # The model the user asked for (their own coding agent's), and the user's secrets the launch
    # named, set for the job's commands (Atlas's coding agent's).
    model: str | None = None
    secrets: dict[str, str] | None = None


@dataclass(frozen=True)
class FollowUp:
    """More work for a job: its words, how it reaches a working job (`mode`: after its current
    reply, at its next step, or ending its turn first), the relay with a live token for a job
    whose turn ended, what it hands over, and, when a later task of the job's chat (or a
    routine's next run) takes over a job that ended, the task it belonged to (`taken_from`)."""

    text: str
    mode: ReplyMode = "queue"
    relay: ModelRelay | None = None
    attachments: Attachments = Attachments()
    taken_from: TakenFrom | None = None
    secrets: dict[str, str] | None = None


class CodingAgentDriver(Protocol):
    """One coding agent. Starting the same job again answers its receipt, never a second job; a
    receipt stays readable once the job ends."""

    async def start(self, launch: Launch, asker: Asker) -> CodingJobReceipt: ...

    async def status(self, job_id: str, asker: Asker) -> CodingJobReceipt: ...

    async def status_if_awake(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        """The receipt without claiming the asking task or waking the machine it runs on."""
        ...

    async def transcript(self, job_id: str, asker: Asker) -> dict[str, Any]: ...

    async def dump(self, job_id: str, asker: Asker) -> CodingDump:
        """The job's full transcript as it stands, written to a file where it runs."""
        ...

    async def reply(self, job_id: str, follow_up: FollowUp, asker: Asker) -> CodingJobReceipt: ...

    async def cancel(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        """End the job, `asker` being the task it belongs to, stopped or not, without claiming
        that task."""
        ...

    async def cancel_if_awake(self, job_id: str, asker: Asker) -> CodingJobReceipt | None:
        """`cancel`, without waking the machine it runs on; None when it has no such job."""
        ...

    def result(self, receipt: CodingJobReceipt) -> Result:
        """How the job stands, in the words the engine keeps and tells its run."""
        ...

    async def work(self, receipt: CodingJobReceipt, asker: Asker) -> bytes | None:
        """A git bundle of the job's Work branch since it started, as it ended, read without
        claiming the asking task or waking the machine; None when the branch didn't move."""
        ...

    async def artifacts(self, receipt: CodingJobReceipt, asker: Asker) -> list[tuple[str, bytes]]:
        """Each screenshot and recording the job's summary names, by its path where it ran, read
        as `work` is."""
        ...


class AtlasCodingAgent:
    """Atlas's coding agent on the cloud computer."""

    def __init__(self, jobs: CodingJobs) -> None:
        self._jobs = jobs

    async def start(self, launch: Launch, asker: Asker) -> CodingJobReceipt:
        assert launch.relay is not None, "Atlas's coding agent's model calls go to the relay"
        return await self._jobs.start(
            launch.job_id,
            directory=launch.directory,
            prompt=launch.prompt,
            relay=launch.relay,
            asker=asker,
            brief=launch.brief,
            work_branch=launch.work_branch,
            attachments=launch.attachments,
            secrets=launch.secrets,
        )

    async def status(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        return await self._jobs.status(job_id, asker)

    async def status_if_awake(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        return await self._jobs.status_if_awake(job_id, asker)

    async def transcript(self, job_id: str, asker: Asker) -> dict[str, Any]:
        return await self._jobs.transcript(job_id, asker)

    async def dump(self, job_id: str, asker: Asker) -> CodingDump:
        return await self._jobs.dump(job_id, asker)

    async def reply(self, job_id: str, follow_up: FollowUp, asker: Asker) -> CodingJobReceipt:
        return await self._jobs.reply(
            job_id,
            follow_up.text,
            asker,
            mode=follow_up.mode,
            relay=follow_up.relay,
            attachments=follow_up.attachments,
            taken_from=follow_up.taken_from,
            secrets=follow_up.secrets,
        )

    async def cancel(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        return await self._jobs.cancel(job_id, asker)

    async def cancel_if_awake(self, job_id: str, asker: Asker) -> CodingJobReceipt | None:
        return await self._jobs.cancel_if_awake(job_id, asker)

    def result(self, receipt: CodingJobReceipt) -> Result:
        return Result(
            state=receipt.state,
            branch=receipt.branch,
            commits=receipt.commits,
            summary=receipt.summary,
            error=receipt.error,
            transcript=receipt.transcript,
            artifacts=tuple(
                Artifact(each.path, each.kind, each.bytes) for each in receipt.artifacts
            ),
            changes=Changes(receipt.changes.added, receipt.changes.removed, receipt.changes.files)
            if receipt.changes
            else None,
        )

    async def work(self, receipt: CodingJobReceipt, asker: Asker) -> bytes | None:
        if receipt.work is None:
            return None
        return await self._jobs.work_if_awake(receipt.job_id, receipt.work, asker)

    async def artifacts(self, receipt: CodingJobReceipt, asker: Asker) -> list[tuple[str, bytes]]:
        return [
            (each.path, await self._jobs.work_if_awake(receipt.job_id, each, asker))
            for each in receipt.artifacts
        ]


# What the run is told when the user's own coding agent couldn't work, by why (the receipt's
# trouble), and how the user can put it right besides handing the job to Atlas's coding agent.
_TROUBLE: dict[UsersAgent, dict[str, str]] = {
    "claude_code": {
        "not_installed": "Claude Code couldn't be installed on the cloud computer",
        "not_signed_in": (
            "Claude Code isn't signed in on the cloud computer: the user's Claude API key"
            " (ANTHROPIC_API_KEY) didn't reach it"
        ),
        "bad_key": "Anthropic refused the user's Claude API key, so Claude Code couldn't work",
    },
    "codex": {
        "not_installed": "Codex couldn't be installed on the cloud computer",
        "not_signed_in": (
            "Codex isn't signed in on the cloud computer (or OpenAI refused its sign-in there),"
            " and no OpenAI API key (OPENAI_API_KEY) reached it"
        ),
        "bad_key": "OpenAI refused the user's OpenAI API key, so Codex couldn't work",
    },
}
_OFFER = (
    ". Tell the user so plainly, and offer to hand the job to Atlas's coding agent instead"
    " (launch again without agent)"
)
_PUT_RIGHT: dict[UsersAgent, str] = {
    "claude_code": ", or to save a working key with RequestSecret (name ANTHROPIC_API_KEY)",
    "codex": (
        ", or, first, to sign in to Codex on the cloud computer once (CodingAgent action sign_in,"
        " agent codex: a link and a one-time code the user opens on any device), or to save an"
        " OpenAI API key with RequestSecret (name OPENAI_API_KEY)"
    ),
}


class UsersCodingAgent(AtlasCodingAgent):
    """The user's own coding agent `agent` (Claude Code, Codex) on the cloud computer, given the
    user's command `secrets` (a key among them) on each start and follow-up; its model calls go
    to its provider under the user's own sign-in or key, never through Atlas's relay."""

    def __init__(self, jobs: CodingJobs, agent: UsersAgent, secrets: dict[str, str]) -> None:
        super().__init__(jobs)
        self._agent: UsersAgent = agent
        self._secrets = secrets

    async def start(self, launch: Launch, asker: Asker) -> CodingJobReceipt:
        return await self._jobs.start_own(
            launch.job_id,
            agent=self._agent,
            directory=launch.directory,
            prompt=launch.prompt,
            secrets=self._secrets,
            asker=asker,
            brief=launch.brief,
            work_branch=launch.work_branch,
            attachments=launch.attachments,
            model=launch.model,
        )

    async def reply(self, job_id: str, follow_up: FollowUp, asker: Asker) -> CodingJobReceipt:
        return await self._jobs.reply(
            job_id,
            follow_up.text,
            asker,
            mode=follow_up.mode,
            attachments=follow_up.attachments,
            taken_from=follow_up.taken_from,
            secrets=self._secrets,
        )

    def result(self, receipt: CodingJobReceipt) -> Result:
        result = super().result(receipt)
        troubles = _TROUBLE[self._agent]
        if receipt.trouble not in troubles:
            return result
        put_right = "" if receipt.trouble == "not_installed" else _PUT_RIGHT[self._agent]
        name = KINDS[self._agent].name
        said = f" {name} said: {receipt.error}" if receipt.error else ""
        return replace(result, error=f"{troubles[receipt.trouble]}{_OFFER}{put_right}.{said}")


def driver(
    agent: str, computer: CloudComputer, secrets: dict[str, str] | None = None
) -> CodingAgentDriver | None:
    """The driver of `agent` on `computer`, the user's own given their command `secrets` (none
    when the driver only reads and stops jobs); None for a coding agent Atlas can't drive."""
    if (own := users(agent)) is not None:
        return UsersCodingAgent(computer.coding_jobs, own, secrets or {})
    return AtlasCodingAgent(computer.coding_jobs) if agent == ATLAS else None


async def model_relay_address(broker: RouteBroker | None = None) -> str | None:
    """The base address Atlas's coding agent reaches the model relay at: on the server the route
    broker's answer, built from the server's public address and this profile's name
    (`model_relay_route.address`); elsewhere config.yaml's `model_relay:` (a developer's tunnel).
    None where neither names one, or the broker can't answer."""
    broker = broker or RouteBroker()
    if broker.present():
        try:
            return await broker.model_relay()
        except NotRouted:
            return None
    named = config.setting("model_relay")
    return named.rstrip("/") if isinstance(named, str) and named.strip() else None
