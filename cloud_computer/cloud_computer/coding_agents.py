"""Whose coding job a request is about: Atlas's coding agent's (`coding_jobs.py`) or one of the
user's own coding agents' (`own_agent_jobs.py`: Claude Code, Codex), by the agent a start names and
then by the job's id, so the coding routes serve them all the same way; and the device sign-in of
the user's Codex (`codex.sign_in_command`), a command of the asking task."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from cloud_computer import codex
from cloud_computer.claude_code import ClaudeCode
from cloud_computer.coding_jobs import CodingJobs
from cloud_computer.contracts import ManagedCommand, ManagedRunRequest
from cloud_computer.contracts_coding import (
    CodingDump,
    CodingJob,
    CodingJobFile,
    CodingJobReply,
    CodingJobRequest,
    CodingJobStart,
    CodingSignIn,
    CodingTranscript,
)
from cloud_computer.files import Artifact, Conflict
from cloud_computer.opencode import BINARY
from cloud_computer.own_agent_jobs import OwnAgentJobs
from cloud_computer.own_agents import Install
from cloud_computer.terminal import Terminal
from cloud_computer.workspaces import Workspaces

# How long the device sign-in waits for the user: its code is valid 15 minutes, and the first use
# installs Codex before it.
SIGN_IN_SECONDS = 30 * 60


@dataclass(frozen=True)
class CodingSetup:
    """What the coding jobs run: Atlas's coding agent (`agent`), whose server is checked on after
    `quiet` seconds with no news from it, and the user's Claude Code and Codex installed as
    `claude_code` and `codex` say (else from the release's lockfile), each of their jobs looked
    at every `poll` seconds."""

    agent: Path = BINARY
    poll: float = 2.0
    quiet: float = 30.0
    claude_code: Install | None = None
    codex: Install | None = None

    def agents(self, terminal: Terminal, workspaces: Workspaces, data_dir: Path) -> "CodingAgents":
        """Every coding agent's jobs behind one door."""
        own = (
            ClaudeCode(self.claude_code) if self.claude_code else ClaudeCode(),
            codex.Codex(self.codex) if self.codex else codex.Codex(),
        )
        return CodingAgents(
            terminal,
            CodingJobs(terminal, workspaces, data_dir, self.agent, self.quiet),
            *(OwnAgentJobs(terminal, workspaces, data_dir, program, self.poll) for program in own),
        )


class CodingAgents:
    def __init__(self, terminal: Terminal, atlas: CodingJobs, *own: OwnAgentJobs) -> None:
        self._terminal = terminal
        self._atlas = atlas
        self._own = {jobs.program.agent: jobs for jobs in own}

    async def start(self, request: CodingJobStart) -> CodingJob:
        if (jobs := self._own.get(request.agent)) is not None:
            others = (other for other in self._own.values() if other is not jobs)
            if any(other.holds(request.job_id) for other in others):
                raise Conflict("That coding job's id already belongs to other work.")
            return await jobs.start(request)
        if any(other.holds(request.job_id) for other in self._own.values()):
            raise Conflict("That coding job's id already belongs to other work.")
        return await self._atlas.start(request)

    def status(self, request: CodingJobRequest) -> CodingJob:
        return self._of(request).status(request)

    async def transcript(self, request: CodingJobRequest) -> CodingTranscript:
        return await self._of(request).transcript(request)

    async def dump(self, request: CodingJobRequest) -> CodingDump:
        return await self._of(request).dump(request)

    async def file(self, request: CodingJobFile) -> Artifact:
        """The job's Work branch bundle or one of its artifacts, its owner checked: every coding
        agent's receipt keeps them the same way."""
        return await asyncio.to_thread(self._of(request).output, request)

    async def reply(self, request: CodingJobReply) -> CodingJob:
        return await self._of(request).reply(request)

    async def cancel(self, request: CodingJobRequest) -> CodingJob:
        return await self._of(request).cancel(request)

    async def sign_in(self, request: CodingSignIn) -> ManagedCommand:
        """Start the device sign-in of the user's Codex as the asking task's command, one of a
        coding job's (`coding_job`): it runs Codex from the folder its jobs can change, so it sees
        none of the user's other logins either."""
        program = self._own[request.agent].program
        assert isinstance(program, codex.Codex)
        return await self._terminal.start_long(
            ManagedRunRequest(
                session_id=request.session_id,
                trigger=request.trigger,
                task_id=request.task_id,
                epoch=request.epoch,
                folder=request.folder,
                command_id=request.command_id,
                command=codex.sign_in_command(program.install),
                timeout=SIGN_IN_SECONDS,
            ),
            SIGN_IN_SECONDS,
            coding_job=True,
        )

    def recover(self) -> None:
        self._atlas.recover()
        for jobs in self._own.values():
            jobs.recover()

    async def aclose(self) -> None:
        await self._atlas.aclose()
        for jobs in self._own.values():
            await jobs.aclose()

    def _of(self, request: CodingJobRequest) -> CodingJobs | OwnAgentJobs:
        return next(
            (jobs for jobs in self._own.values() if jobs.holds(request.job_id)), self._atlas
        )
