"""The coding job routes (`/coding/...`, declared in `routes.py`): start, status, transcript, dump,
the job's own files (its Work branch bundle and artifacts), reply and cancel, served by
`coding_agents.CodingAgents`: Atlas's coding agent's jobs and the user's Claude Code's and Codex's;
and the device sign-in of the user's Codex."""

from fastapi import FastAPI, Response

from cloud_computer.coding_agents import CodingAgents
from cloud_computer.contracts import ManagedCommand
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


def add_coding_routes(app: FastAPI, jobs: CodingAgents) -> None:
    @app.post("/coding/start")
    async def start(request: CodingJobStart) -> CodingJob:
        return await jobs.start(request)

    @app.post("/coding/status")
    def status(request: CodingJobRequest) -> CodingJob:
        return jobs.status(request)

    @app.post("/coding/transcript")
    async def transcript(request: CodingJobRequest) -> CodingTranscript:
        return await jobs.transcript(request)

    @app.post("/coding/dump")
    async def dump(request: CodingJobRequest) -> CodingDump:
        return await jobs.dump(request)

    @app.post("/coding/file")
    async def file(request: CodingJobFile) -> Response:
        kept = await jobs.file(request)
        return Response(kept.content, media_type="application/octet-stream")

    @app.post("/coding/reply")
    async def reply(request: CodingJobReply) -> CodingJob:
        return await jobs.reply(request)

    @app.post("/coding/cancel")
    async def cancel(request: CodingJobRequest) -> CodingJob:
        return await jobs.cancel(request)

    @app.post("/coding/sign-in")
    async def sign_in(request: CodingSignIn) -> ManagedCommand:
        return await jobs.sign_in(request)
