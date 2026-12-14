"""Whose coding job a request is about: Atlas's coding agent's or one of the user's own agents'."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from cloud_computer import codex
from cloud_computer.acp import Acp
from cloud_computer.claude_code import ClaudeCode
from cloud_computer.coding_jobs import CodingJobs
from cloud_computer.contracts import ManagedCommand, ManagedRunRequest
from cloud_computer.contracts_coding import (
    CodingDiff,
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
from cloud_computer.pi import Pi
from cloud_computer.terminal import Terminal
from cloud_computer.workspaces import Workspaces

# Codex's device code lasts 15 minutes, and its first use installs Codex before it.
SIGN_IN_SECONDS = 30 * 60


@dataclass(frozen=True)
class CodingSetup:
    """What the coding jobs run: Atlas's agent's server is checked after `quiet` seconds of
    silence, and each job is looked at every `poll` seconds."""

    agent: Path = BINARY
    poll: float = 2.0
    quiet: float = 30.0
    claude_code: Install | None = None
    codex: Install | None = None
    pi: Install | None = None
    pi_binary: str | None = None

    def agents(self, terminal: Terminal, workspaces: Workspaces, data_dir: Path) -> "CodingAgents":
        pi_program = (
            Pi(binary=self.pi_binary, install=self.pi)
            if self.pi is not None
            else Pi(binary=self.pi_binary)
        )
        own = (
            pi_program,
            Acp(),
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
            if self._atlas.holds(request.job_id) or any(
                other.holds(request.job_id) for other in others
            ):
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

    async def diff(self, request: CodingJobRequest) -> CodingDiff:
        return await self._of(request).diff(request)

    async def file(self, request: CodingJobFile) -> Artifact:
        """The job's Work branch bundle or one of its artifacts, its owner checked."""
        return await asyncio.to_thread(self._of(request).output, request)

    async def reply(self, request: CodingJobReply) -> CodingJob:
        return await self._of(request).reply(request)

    async def cancel(self, request: CodingJobRequest) -> CodingJob:
        return await self._of(request).cancel(request)

    async def sign_in(self, request: CodingSignIn) -> ManagedCommand:
        """Start the device sign-in of the user's Codex as the asking task's command."""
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
            coding_job=request.agent,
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
