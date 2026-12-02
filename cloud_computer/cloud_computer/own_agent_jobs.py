"""Coding jobs done by one of the user's own coding agents (`own_agents.Program`: Claude Code,
`claude_code.py`; Codex, `codex.py`): the same job as Atlas's coding agent's (`coding_jobs.py`),
sharing its receipt, Work branch, transcript, work bundle and the task's Stop
(`coding_receipts.py`), each job one live session: one process of the program, a terminal command
of the job's task, that stays up while the job works and takes every message it is told.

The service tells the process through the job's inbox, numbered files it uploads in the home
folder that the command feeds to the program's standard input (`own_agents.inbox_reader`), and
reads back the JSON lines it writes. The first message is told once the program can take it; a
follow-up told while it works is told at once to steer the running turn (`steer`), kept until the
program is idle (`queue`), or told after its turn is stopped, the session kept (`interrupt`). Once
the program is idle with nothing kept for it, the job ends as its last turn went, and the process
stops. A follow-up told after the end starts a process again on the same session, as does one
kept when the process ended on its own (it crashed): the new process is told what was kept. A
process that ended before the turn of the last message it was told ended (it crashed during a
follow-up) never ends the job done with an earlier turn's result: it failed, or was stopped.
While it works, the receipt takes its change counts and the artifacts it saved every few looks.
The job's lock holds its watch, a follow-up and a cancel apart, so a cancel that waited on an end
answers that end.

The user's command secrets (their key among them) come with the start and with each follow-up and
are kept nowhere at rest: the process is given them when it starts, and a follow-up after the end
must bring them again. A key or sign-in the provider refuses ends the job at its first retry rather
than minutes later.
"""

import asyncio
from dataclasses import replace
from pathlib import Path
from typing import Any

from cloud_computer.coding_files import FOLDER, Delivered, told, with_temporary_folder
from cloud_computer.coding_receipts import ENDED, UNEXPECTED, Receipts, answer
from cloud_computer.contracts import ManagedRunRequest
from cloud_computer.contracts_coding import (
    CodingDump,
    CodingJob,
    CodingJobFile,
    CodingJobReply,
    CodingJobRequest,
    CodingJobStart,
    CodingTranscript,
)
from cloud_computer.files import Artifact, Conflict, FileRefusal, NoSuchFile
from cloud_computer.own_agents import Line, Outcome, Program, Shown, events, inbox_file, lines
from cloud_computer.terminal import LONGEST, Terminal
from cloud_computer.workspaces import Workspaces

# The most of the program's own log a failure it didn't explain carries.
_LOG_TAIL = 600
# How many looks apart the receipt takes a working job's progress.
_PROGRESS_LOOKS = 5


class OwnAgentJobs:
    def __init__(
        self,
        terminal: Terminal,
        workspaces: Workspaces,
        data_dir: Path,
        program: Program,
        poll: float = 2.0,
    ) -> None:
        """Jobs of `program` whose receipts are kept in `data_dir`'s folder named for it
        (`claude-code/`, `codex/`), looked at every `poll` seconds."""
        self.program = program
        self._terminal = terminal
        self._workspaces = workspaces
        self._receipts = Receipts(
            terminal, workspaces, data_dir / _records(program) / "coding-jobs", self._failed
        )
        self._poll = poll
        self._keys: dict[str, dict[str, str]] = {}
        # One change at a time to a job's receipt: its watch and a follow-up both change it.
        self._locks: dict[str, asyncio.Lock] = {}

    def holds(self, job_id: str) -> bool:
        """Whether `job_id` is a job of this program's."""
        return self._receipts.read(job_id) is not None

    async def start(self, request: CodingJobStart) -> CodingJob:
        """Start the job, or answer its receipt when this very start came before."""
        fields: dict[str, Any] = {
            "agent": self.program.agent,
            "brief": request.brief,
            "model": request.model,
            "session": None,
            "resumable": False,
            "served": 0,
            "command": None,
            "pending": [],
            "told": 0,
            "sent": 0,
            "from": 0,
            "answered": [],
            "opened": False,
            "looks": 0,
        }

        async def first(record: dict[str, Any], handed: list[Delivered]) -> None:
            self._keys[request.job_id] = self._own(request.secrets)
            try:
                before = await self._receipts.prepare(record)
            except FileRefusal as refused:
                await self._ended(record, "failed", error=str(refused))
                return
            async with self._lock(request.job_id):
                record = self._receipts.loaded(request.job_id)
                record.update(before=before, prepared=True)
                record["pending"] = [self._message(request.prompt, handed), *record["pending"]]
                self._receipts.save(record)
            await self._process(request.job_id)

        return await self._receipts.start(request, fields, first)

    def status(self, request: CodingJobRequest) -> CodingJob:
        return answer(self._receipts.owned(request))

    def output(self, request: CodingJobFile) -> Artifact:
        return self._receipts.output(request)

    async def transcript(self, request: CodingJobRequest) -> CodingTranscript:
        messages = self._messages(self._receipts.owned(request))
        return self._receipts.transcript(request, messages)

    async def dump(self, request: CodingJobRequest) -> CodingDump:
        """Write the job's full transcript as it stands to the home folder."""
        messages = self._messages(self._receipts.owned(request))
        return self._receipts.dump(request, messages)

    async def reply(self, request: CodingJobReply) -> CodingJob:
        receipts = self._receipts
        program = self.program
        async with self._lock(request.job_id):
            record = (
                receipts.taken_over(request) if request.from_task_id else receipts.owned(request)
            )
            if (
                record["state"] in ENDED
                and program.needs_key
                and program.key not in request.secrets
            ):
                raise Conflict(
                    f"The job has ended: a follow-up needs the user's {program.key} again."
                )
            # A follow-up with no secrets keeps those the job has, for a process started again.
            kept = self._keys.get(request.job_id, {})
            self._keys[request.job_id] = {**kept, **self._own(request.secrets)}
            message = self._message(
                request.text, receipts.handed(request, Path(record["directory"]))
            )
            if record["state"] in ENDED:
                # No process runs it until its turn comes: what it is told meanwhile is kept.
                record.update(
                    ended_at=None, error=None, trouble=None, pending=[message], command=None
                )
                receipts.take_turn(record, lambda: self._process(request.job_id))
                return answer(record)
            # Before the first message was told, a steer or an interrupt waits behind it (the
            # look then tells it as its mode says); after, it acts at once.
            message["mode"] = request.mode
            told = record["command"] is not None and record["told"] > 0
            if request.mode == "interrupt" and told:
                self._interrupted(record, message)
                record["pending"] = [message, *record["pending"]]
            elif request.mode == "steer" and told and self._tell(record, message):
                pass
            else:
                record["pending"] = [*record["pending"], message]
            receipts.save(record)
            return answer(record)

    async def cancel(self, request: CodingJobRequest) -> CodingJob:
        """End the job stopped; one that ended first, its end written while the cancel waited on
        its lock, answers that end."""
        async with self._lock(request.job_id):
            record = self._receipts.owned(request)
            if record["state"] in ENDED:
                return answer(record)
            await self._receipts.stop_driving(request.job_id)
            record = self._receipts.owned(request)
            if record["state"] not in ENDED:
                if (command := record["command"]) is not None:
                    await self._terminal.stop(record["session_id"], command)
                await self._ended(record, "stopped")
            return answer(record)

    async def _failed(self, job_id: str) -> None:
        """End the job failed, its watch having broken on an error nobody foresaw."""
        async with self._lock(job_id):
            record = self._receipts.loaded(job_id)
            if record["state"] not in ENDED:
                if (command := record["command"]) is not None:
                    await self._terminal.stop(record["session_id"], command)
                await self._ended(record, "failed", error=UNEXPECTED)

    def recover(self) -> None:
        """Watch again the jobs a restart left working (their processes are the terminal's and
        lived on); one left starting never got its process going."""
        self._receipts.recover(self._watched)

    async def aclose(self) -> None:
        """Stop watching; the jobs' processes are the terminal's and outlive the service."""
        await self._receipts.aclose()

    async def _process(self, job_id: str) -> None:
        """Start the job's process and watch it to the job's end."""
        async with self._lock(job_id):
            started = await self._started(self._receipts.loaded(job_id))
        if started:
            await self._watched(job_id)

    async def _started(self, record: dict[str, Any]) -> bool:
        """Start the job's process on its session, told what the program is told first; whether
        it started (with no key it ends the job). Called holding the job's lock."""
        program = self.program
        job_id = record["job_id"]
        secrets = self._keys.get(job_id, {})
        self._receipts.hide(job_id, secrets.values())
        if program.needs_key and program.key not in secrets:
            record["trouble"] = "not_signed_in"
            error = f"No key reached {program.name}: the user's {program.key} isn't saved."
            await self._ended(record, "failed", error=error)
            return False
        resume = bool(record["session"]) and bool(record["resumable"])
        if not resume:
            record["session"] = program.new_session()
        record["served"] += 1
        record.update(
            command=f"coding:{job_id}:{record['served']}",
            state="working",
            trouble=None,
            told=0,
            sent=0,
            answered=[],
            opened=False,
            looks=0,
            **{"from": len(self._said(record))},
        )
        record["resume"] = resume
        self._receipts.save(record)
        await self._terminal.start_long(
            ManagedRunRequest(
                session_id=record["session_id"],
                trigger=record["trigger"],
                task_id=record["task_id"],
                folder=record["folder"],
                command_id=record["command"],
                # Its output, inbox and temporary files live in the home folder's coding-jobs/.
                command=with_temporary_folder(
                    job_id,
                    program.command(
                        directory=record["directory"],
                        inbox=_in_home(self._inbox(record)),
                        output=_in_home(self._output(job_id)),
                        log=_in_home(self._log(job_id)),
                        session=record["session"],
                        resume=resume,
                        brief=record["brief"],
                        model=record.get("model"),
                    ),
                ),
                timeout=3600,
                secrets=secrets,
            ),
            LONGEST,
            coding_job=True,
        )
        return True

    def _again(self, record: dict[str, Any], status: str, went: Outcome) -> bool:
        """Whether a process that ended starts again to be told the follow-ups kept for it: it
        ended on its own, not refused or missing, after taking at least one message (so each
        start tells one more and a process that dies at once is not started forever), with its
        key still at hand."""
        program = self.program
        keyed = not program.needs_key or program.key in self._keys.get(record["job_id"], {})
        return (
            bool(record["pending"])
            and status != "stopped"
            and went.trouble is None
            and record["told"] > 0
            and keyed
        )

    async def _watched(self, job_id: str) -> None:
        """Look at the job's process every poll until the job ends: answer what the program asks,
        tell it the next message kept for it once it is idle, take the job's progress, and end the
        job once it is idle with nothing kept, or its process ended or was refused."""
        while True:
            async with self._lock(job_id):
                if await self._looked(job_id):
                    return
            await asyncio.sleep(self._poll)

    async def _looked(self, job_id: str) -> bool:
        """One look at the job (`_watched`); whether it has ended."""
        program = self.program
        record = self._receipts.loaded(job_id)
        if record["state"] in ENDED:
            return True
        ran = await self._receipts.command(record, record["command"])
        said = self._process_said(record)
        if (session := program.session(said)) is not None:
            record["session"] = session
            record["resumable"] = record["resumable"] or record["told"] > 0
        if ran is None:
            lost = f"{program.name} stopped answering; how far it got is in the transcript."
            await self._ended(record, "unknown", error=lost)
            return True
        if ran.status != "running":
            went = self._last_turn(said, record["told"], stopped=ran.status == "stopped")
            record["trouble"] = went.trouble
            if self._again(record, ran.status, went):
                return not await self._started(record)
            if record["pending"] and went.state == "done":
                lost = f"{program.name} ended before it was told the follow-up: send it again."
                await self._ended(record, "failed", error=lost)
            else:
                await self._ended(record, went.state, error=went.error)
            return True
        if (trouble := program.refused(said)) is not None:
            record["trouble"] = trouble
            went = program.outcome(said, stopped=True)
            await self._ended(record, "failed", error=went.error)
            return True
        if not record.get("opened", True):
            opening = program.opening(
                said,
                directory=record["directory"],
                session=record["session"],
                resume=record["resume"],
                brief=record["brief"],
                model=record.get("model"),
            )
            if opening is not None:
                self._write(record, opening)
                record["opened"] = True
        for asked, line in program.answers(said, set(record["answered"])):
            self._write(record, [line])
            record["answered"] = [*record["answered"], asked]
        if program.idle(said, record["told"]):
            if record["pending"] and self._tell(record, record["pending"][0]):
                record["pending"] = record["pending"][1:]
                self._receipts.save(record)
                return False
            went = program.outcome(said, stopped=False)
            record["trouble"] = went.trouble
            await self._ended(record, went.state, error=went.error)
            return True
        # A steer or an interrupt kept while the first message was told goes ahead of what
        # was queued: the steer told now, the interrupt stopping the turn and told next.
        urgent = next(
            (m for m in record["pending"] if m.get("mode") in ("steer", "interrupt")), None
        )
        if urgent is not None and record["told"] > 0:
            others = [m for m in record["pending"] if m is not urgent]
            if urgent["mode"] == "steer" and self._tell(record, urgent):
                record["pending"] = others
            elif urgent["mode"] == "interrupt" and not urgent.get("interrupted"):
                self._interrupted(record, urgent)
                record["pending"] = [urgent, *others]
        record["looks"] += 1
        if record["looks"] % _PROGRESS_LOOKS == 0:
            await self._receipts.progress(record)
        self._receipts.save(record)
        return False

    def _last_turn(self, said: list[Line], told: int, *, stopped: bool) -> Outcome:
        """How the turn of the last of the `told` messages went, its process having ended: as the
        program says, unless it ended before that turn did, when an earlier turn's result is not
        this one's (it failed, or was stopped)."""
        program = self.program
        went = program.outcome(said, stopped=stopped)
        if program.idle(said, told) or went.trouble is not None or went.state == "failed":
            return went
        if stopped:
            return replace(went, state="stopped", error=None)
        cut = f"{program.name} stopped before it finished; how far it got is in the transcript."
        return replace(went, state="failed", error=cut)

    def _interrupted(self, record: dict[str, Any], message: dict[str, Any]) -> None:
        """Stop the running turn for `message`, told next; a turn not yet seen running is stopped
        at a later look."""
        stopping = self.program.interrupt(self._process_said(record), record["sent"] + 1)
        self._write(record, stopping)
        message["interrupted"] = bool(stopping)

    def _tell(self, record: dict[str, Any], message: dict[str, Any]) -> bool:
        """Tell the process `message` now; whether it could be told yet."""
        said = self._process_said(record)
        told = self.program.tell(
            said, record["told"] + 1, str(message["text"]), self._shown(record, message)
        )
        if told is None:
            return False
        self._write(record, told)
        record["told"] += 1
        return True

    def _write(self, record: dict[str, Any], said: list[Line]) -> None:
        """The next file of the job's inbox, holding `said`."""
        if not said:
            return
        record["sent"] += 1
        files = self._workspaces.files(record["task_id"], record["folder"])
        files.upload(
            record["session_id"],
            inbox_file(self._inbox(record), record["sent"]),
            lines(said),
            0,
            end=True,
        )
        self._receipts.save(record)

    def _shown(self, record: dict[str, Any], message: dict[str, Any]) -> list[Shown]:
        """The images a message shows, read from the job's repository as any file is read."""
        files = self._workspaces.files(record["task_id"], record["folder"])
        shown: list[Shown] = []
        images: list[dict[str, str]] = message.get("images") or []
        for image in images:
            try:
                data = files.artifact(image["path"]).content
            except (FileRefusal, NoSuchFile, Conflict):
                continue
            shown.append(Shown(path=image["full"], media_type=image["type"], data=data))
        return shown

    def _message(self, text: str, handed: list[Delivered]) -> dict[str, Any]:
        """A message as the job keeps it until it is told: its words naming the files it was
        given, and its images by their home folder path and full path."""
        home = self._workspaces.home().resolve()
        images = [
            {
                "path": "~/" + each.full.relative_to(home).as_posix(),
                "full": str(each.full),
                "type": each.image,
            }
            for each in handed
            if each.image
        ]
        return {"text": told(text, handed), "images": images}

    async def _ended(self, record: dict[str, Any], state: str, *, error: str | None = None) -> None:
        """End the job (`Receipts.end`), then stop its process; a failure the program didn't
        explain, or a failed install, carries the end of what it wrote besides its output."""
        self._keys.pop(record["job_id"], None)
        record["pending"] = []
        unexplained = record.get("trouble") in (None, "not_installed") and record["served"]
        if state == "failed" and unexplained and (tail := self._log_tail(record)):
            error = f"{error} It wrote: {tail}"
        await self._receipts.end(record, state, self._messages(record), error=error)
        if record["command"] is not None:
            await self._terminal.stop(record["session_id"], record["command"])

    def _own(self, secrets: dict[str, str]) -> dict[str, str]:
        """Those of the user's secrets the program reads; any other (a GitHub token) never
        reaches it."""
        return {name: value for name, value in secrets.items() if name in self.program.secrets}

    def _lock(self, job_id: str) -> asyncio.Lock:
        return self._locks.setdefault(job_id, asyncio.Lock())

    def _log_tail(self, record: dict[str, Any]) -> str:
        files = self._workspaces.files(record["task_id"], record["folder"])
        try:
            data = files.artifact(self._log(record["job_id"])).content
        except FileRefusal:
            return ""
        return data.decode(errors="replace").strip()[-_LOG_TAIL:]

    def _messages(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        """What was said in the job: every message the program took and what it said and did."""
        return self.program.messages(self._said(record))

    def _said(self, record: dict[str, Any]) -> list[Line]:
        """Every line the program wrote for the job, read without following a link."""
        files = self._workspaces.files(record["task_id"], record["folder"])
        try:
            data = files.artifact(self._output(record["job_id"])).content
        except FileRefusal:
            return []
        return events(data)

    def _process_said(self, record: dict[str, Any]) -> list[Line]:
        """The lines the job's current process wrote."""
        return self._said(record)[record["from"] :]

    def _inbox(self, record: dict[str, Any]) -> str:
        return f"~/{FOLDER}/{record['job_id']}.{_records(self.program)}.inbox-{record['served']}"

    def _output(self, job_id: str) -> str:
        return f"~/{FOLDER}/{job_id}.{_records(self.program)}.jsonl"

    def _log(self, job_id: str) -> str:
        return f"~/{FOLDER}/{job_id}.{_records(self.program)}.log"


def _records(program: Program) -> str:
    """The program's own name on the data disk and in the job's files: claude-code, codex."""
    return program.agent.replace("_", "-")


def _in_home(path: str) -> str:
    return "$HOME/" + path.removeprefix("~/")
