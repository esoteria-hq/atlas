"""Interactive REPL and headless `-p` turn runner for `atlas code`."""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal, cast

from atlas.code_cli.client import AtlasWsClient, CliTarget, JsonObject, RpcCallError, SessionEvent
from atlas.code_cli.render import TerminalRenderer, should_use_color
from atlas.code_cli.slash import (
    LineReader,
    SlashContext,
    SubmitPrompt,
    handle_slash,
    resolve_harness_alias,
)


@dataclass(frozen=True)
class CliOptions:
    """Resolved runtime flags for `atlas code`."""

    workspace: Path
    create_worktree: bool = False
    worktree_name: str | None = None
    prompt: str | None = None
    print_mode: bool = False
    resume: str | None = None
    resume_latest: bool = False
    list_sessions: bool = False
    run_import: bool = False
    import_source: str = "all"
    dry_run: bool = False
    model: str | None = None
    advisor: str | None = None
    advisor_effort: str | None = None
    effort: str | None = None
    approval_mode: str | None = None
    device: str | None = None
    harness: str = "atlas"
    output_json: bool = False
    no_color: bool = False


@dataclass(frozen=True)
class TurnIO:
    """Terminal I/O hooks and interactivity mode for one streamed turn."""

    ui: TerminalRenderer
    interactive: bool
    read_line: LineReader


type TurnStatus = Literal["complete", "interrupted", "error", "yielded"]


@dataclass
class TurnOutcome:
    """Result returned by one streamed Atlas Code turn."""

    status: TurnStatus
    text: str
    error: str | None = None
    usage: JsonObject | None = None


async def _default_read_line(prompt: str) -> str | None:
    try:
        return await asyncio.to_thread(input, prompt)
    except EOFError:
        return None


async def _resolve_device_id(client: AtlasWsClient, device_arg: str | None) -> str | None:
    if not device_arg or device_arg.lower() == "local":
        return None
    listing = await client.call("code_device.list", {})
    devices = cast(list[JsonObject], listing.get("devices") or [])
    low = device_arg.lower()
    for dev in devices:
        dev_id = str(dev.get("device_id") or "")
        name = str(dev.get("name") or "")
        if low in (dev_id.lower(), name.lower()) and dev_id:
            return dev_id
    ssh_hosts = cast(list[JsonObject], listing.get("ssh_hosts") or [])
    if any(
        low in (str(h.get("alias") or "").lower(), str(h.get("hostname") or "").lower())
        for h in ssh_hosts
    ):
        res = await client.call("code_device.connect_ssh", {"host": device_arg}, keyed=True)
        dev = cast(JsonObject, res.get("device") or {})
        dev_id = dev.get("device_id")
        if isinstance(dev_id, str) and dev_id:
            return dev_id
    return device_arg


async def open_or_resume_session(client: AtlasWsClient, options: CliOptions) -> JsonObject:
    """Attach to an existing Atlas Code session (`--resume`) or create a fresh bound session."""
    if options.resume or options.resume_latest:
        return await _resume_session(client, options)
    return await _create_session(client, options)


async def _resume_session(client: AtlasWsClient, options: CliOptions) -> JsonObject:
    session_id = options.resume
    if not session_id:
        listed = await client.call("code_session.list", {"limit": 50})
        sessions = cast(list[JsonObject], listed.get("sessions") or [])
        ws_str = str(options.workspace)
        matched = next(
            (s for s in sessions if str(s.get("workspace_root") or "") == ws_str),
            sessions[0] if sessions else None,
        )
        if matched is None:
            raise RpcCallError(4004, "No existing Atlas Code session found to resume.")
        session_id = str(matched["session_id"])
    await client.call("session.resume", {"session_id": session_id})
    got = await client.call("code_session.get", {"session_id": session_id})
    session = got.get("session")
    if not isinstance(session, dict):
        raise RpcCallError(4004, f"Session {session_id!r} is not an Atlas Code session.")
    return await _apply_initial_overrides(client, cast(JsonObject, session), options)


async def _create_session(client: AtlasWsClient, options: CliOptions) -> JsonObject:
    device_id = await _resolve_device_id(client, options.device)
    params: JsonObject = {
        "workspace_root": str(options.workspace),
        "approval_mode": options.approval_mode or ("auto" if options.print_mode else "ask"),
        "harness": resolve_harness_alias(options.harness),
    }
    if options.create_worktree or options.worktree_name:
        params["create_worktree"] = True
    if options.worktree_name:
        params["worktree_name"] = options.worktree_name
    if device_id:
        params["device_id"] = device_id
    if options.model:
        params["model_override"] = options.model
    if options.advisor is not None:
        params["advisor_model"] = None if options.advisor.lower() == "off" else options.advisor
    if options.advisor_effort:
        params["advisor_effort"] = options.advisor_effort

    created = await client.call("code_session.create", params, keyed=True)
    session = cast(JsonObject, created["session"])
    if options.effort:
        updated = await client.call(
            "code_session.update",
            {"session_id": session["session_id"], "effort_override": options.effort},
            keyed=True,
        )
        return cast(JsonObject, updated["session"])
    return session


async def _apply_initial_overrides(
    client: AtlasWsClient,
    session: JsonObject,
    options: CliOptions,
) -> JsonObject:
    patch: JsonObject = {}
    if options.model:
        patch["model_override"] = options.model
    if options.effort:
        patch["effort_override"] = options.effort
    if options.approval_mode:
        patch["approval_mode"] = options.approval_mode
    if options.advisor is not None:
        if options.advisor.lower() == "off":
            patch["clear_advisor_model"] = True
        else:
            patch["advisor_model"] = options.advisor
    if options.advisor_effort:
        patch["advisor_effort"] = options.advisor_effort
    if options.device:
        dev_id = await _resolve_device_id(client, options.device)
        if dev_id is None:
            patch["clear_device_id"] = True
        else:
            patch["device_id"] = dev_id
    if not patch:
        return session
    res = await client.call(
        "code_session.update",
        {"session_id": session["session_id"], **patch},
        keyed=True,
    )
    return cast(JsonObject, res.get("session") or session)


async def _grant_for_session(client: AtlasWsClient, session_id: str, card: JsonObject) -> None:
    body = card.get("body")
    if not isinstance(body, dict):
        return
    b = cast(JsonObject, body)
    command = b.get("command")
    if isinstance(command, str) and command.strip():
        prefix = command.strip().split()[0]
        await client.call(
            "code_session.grant",
            {"session_id": session_id, "scope": "shell_prefix", "pattern": prefix},
            keyed=True,
        )
        return
    tool_name = card.get("kind") or b.get("tool")
    if isinstance(tool_name, str) and tool_name.strip():
        await client.call(
            "code_session.grant",
            {"session_id": session_id, "scope": "tool", "pattern": tool_name.strip()},
            keyed=True,
        )


def _clock(at: float) -> str:
    return datetime.fromtimestamp(at).astimezone().strftime("%a %H:%M")


@dataclass
class _TurnStream:
    client: AtlasWsClient
    session_id: str
    io: TurnIO
    streamed_text: bool = False
    last_text: str = ""
    decided_approvals: set[str] = field(default_factory=set[str])

    async def process(self, event: SessionEvent) -> TurnOutcome | None:
        kind = event.type
        payload = event.payload
        if kind == "message.complete":
            return await self._on_complete(payload)
        if kind == "approval.request":
            await self._on_approval(payload)
        elif kind in ("message.delta", "message.sent_delta"):
            self._on_delta(str(payload.get("text") or ""))
        elif kind == "message.sent":
            self._on_sent(str(payload.get("content") or ""))
        elif kind == "reasoning.thought":
            self.io.ui.thought(str(payload.get("text") or ""))
        elif kind == "tool.start":
            self._on_tool_start(payload)
        elif kind == "tool.output_delta":
            self.io.ui.tool_output_delta(payload)
        elif kind == "tool.complete":
            self.io.ui.tool_complete(payload)
        return None

    def _on_delta(self, chunk: str) -> None:
        if chunk:
            self.io.ui.write(chunk)
            self.streamed_text = True
            self.last_text += chunk

    def _on_sent(self, content: str) -> None:
        if content and not self.streamed_text:
            self.io.ui.line(content)
            self.last_text = content
            self.streamed_text = True

    def _on_tool_start(self, payload: JsonObject) -> None:
        if self.streamed_text:
            self.io.ui.line()
            self.streamed_text = False
        self.io.ui.tool_start(payload)

    async def _on_approval(self, payload: JsonObject) -> None:
        card = payload.get("card")
        if not isinstance(card, dict):
            return
        card_obj = cast(JsonObject, card)
        aid = str(card_obj.get("approval_id") or "")
        if not aid or aid in self.decided_approvals or card_obj.get("status") != "pending":
            return
        self.decided_approvals.add(aid)
        if not self.io.interactive:
            self.io.ui.approval_card(card_obj)
            self.io.ui.line("  (Waiting for approval in Atlas app or re-run with --approval auto)")
            return
        revision = int(card_obj.get("revision") or 1)
        self.io.ui.approval_card(card_obj)
        answer = await self.io.read_line("  [y] Approve  [s] Allow for session  [n] Reject: ")
        choice = (answer or "n").strip().lower()
        if choice in ("y", "yes"):
            await self.client.call(
                "approval.decide",
                {"approval_id": aid, "expected_revision": revision, "decision": "approve"},
            )
            self.io.ui.line("  ✓ Approved")
            return
        if choice in ("s", "session"):
            await _grant_for_session(self.client, self.session_id, card_obj)
            await self.client.call(
                "approval.decide",
                {"approval_id": aid, "expected_revision": revision, "decision": "approve"},
            )
            self.io.ui.line("  ✓ Allowed for session & approved")
            return
        await self.client.call(
            "approval.decide",
            {"approval_id": aid, "expected_revision": revision, "decision": "dismiss"},
        )
        self.io.ui.line("  ✗ Rejected")

    async def _limit_met(self) -> str:
        """The plan's limit the turn now waits out, in words: what the app says on its card."""
        asked = {"session_id": self.session_id, "latest": True}
        listed = await self.client.call("task.list", asked)
        found = cast(list[JsonObject], listed.get("tasks") or [])
        limit = cast(JsonObject, (found[0].get("plan_limit") if found else None) or {})
        plan = str(limit.get("plan") or "The plan this runs on")
        resets, goes_on = limit.get("resets_at"), limit.get("goes_on_at")
        until = f" until {_clock(resets)}" if isinstance(resets, int | float) else ""
        said = f"{plan[:1].upper()}{plan[1:]} is at its limit{until}."
        if isinstance(goes_on, int | float):
            return f"{said} Atlas carries on by itself {_clock(goes_on)}."
        return f"{said} Atlas kept its place: choose how to go on in the app, or write again."

    async def _on_complete(self, payload: JsonObject) -> TurnOutcome:
        final_text = str(payload.get("text") or self.last_text)
        if payload.get("status") == "yielded" and payload.get("held"):
            payload = {**payload, "error": await self._limit_met()}
        if final_text and not self.streamed_text:
            self.io.ui.line(final_text)
        elif self.streamed_text:
            self.io.ui.line()
        self.io.ui.run_complete(payload)
        usage_raw = payload.get("usage")
        usage = cast(JsonObject, usage_raw) if isinstance(usage_raw, dict) else None
        err = payload.get("error")
        raw_status = str(payload.get("status") or "complete")
        status: TurnStatus = (
            raw_status
            if raw_status in ("complete", "interrupted", "error", "yielded")
            else "complete"
        )
        return TurnOutcome(
            status=status,
            text=final_text,
            error=str(err) if err else None,
            usage=usage,
        )


async def run_turn(
    client: AtlasWsClient,
    session_id: str,
    text: str,
    io: TurnIO,
) -> TurnOutcome:
    """Submit `text` to `session_id` and stream live events until `message.complete`."""
    await client.call(
        "prompt.submit",
        {"session_id": session_id, "text": text, "client_message_id": uuid.uuid4().hex},
    )
    stream = _TurnStream(client=client, session_id=session_id, io=io)
    while True:
        try:
            event = await client.next_event()
        except KeyboardInterrupt:
            await client.call("session.interrupt", {"session_id": session_id})
            continue
        if event is None:
            return TurnOutcome("error", stream.last_text, error="Connection to Atlas engine lost.")
        if event.session_id != session_id:
            continue
        if (done := await stream.process(event)) is not None:
            return done


async def _run_list(client: AtlasWsClient, options: CliOptions, ui: TerminalRenderer) -> int:
    res = await client.call("code_session.list", {"limit": 30})
    sessions = cast(list[JsonObject], res.get("sessions") or [])
    if options.output_json:
        sys.stdout.write(json.dumps({"sessions": sessions}, indent=2) + "\n")
        return 0
    if not sessions:
        ui.line("No Atlas Code sessions found.")
        return 0
    for item in sessions:
        sid = str(item.get("session_id") or "")
        repo = str(item.get("repo") or item.get("workspace_root") or "")
        title = str(item.get("title") or "(untitled)")
        ui.line(f"{sid}  {repo}  —  {title}")
    return 0


async def _run_print(
    client: AtlasWsClient,
    session_id: str,
    options: CliOptions,
    io: TurnIO,
) -> int:
    prompt_text = (options.prompt or "").strip()
    if not prompt_text and not sys.stdin.isatty():
        prompt_text = sys.stdin.read().strip()
    if not prompt_text:
        io.ui.line("No prompt provided for -p / --print mode.")
        return 2
    outcome = await run_turn(client, session_id, prompt_text, io)
    if options.output_json:
        payload = {
            "session_id": session_id,
            "status": outcome.status,
            "text": outcome.text,
            "error": outcome.error,
            "usage": outcome.usage,
        }
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    return 0 if outcome.status == "complete" else 1


def _print_scan_preview(scan: JsonObject, ui: TerminalRenderer) -> None:
    mcps = cast(list[JsonObject], scan.get("mcp_servers") or [])
    skills = cast(list[JsonObject], scan.get("skills") or [])
    chats = cast(list[JsonObject], scan.get("chats") or [])
    if not (mcps or skills or chats):
        ui.line(
            "No MCP servers, skills, or recent chats found in Claude Code, Codex, or Antigravity."
        )
        return
    if mcps:
        ui.line(f"MCP servers ({len(mcps)}):")
        for item in mcps:
            tag = " [imported]" if item.get("already_imported") else ""
            ui.line(f"  - {item.get('name')} ({item.get('source')}, {item.get('transport')}){tag}")
    if skills:
        ui.line(f"Skills ({len(skills)}):")
        for item in skills:
            tag = " [imported]" if item.get("already_imported") else ""
            ui.line(f"  - {item.get('name')} ({item.get('source')}){tag}")
    if chats:
        ui.line(f"Recent chats ({len(chats)}):")
        for item in chats:
            tag = " [imported]" if item.get("already_imported") else ""
            title = item.get("title")
            src = item.get("source")
            count = item.get("message_count")
            ui.line(f"  - {title} ({src}, {count} msgs){tag}")


async def run_import_cli(client: AtlasWsClient, options: CliOptions, ui: TerminalRenderer) -> int:
    """Scan and optionally import Claude Code / Codex MCP servers, skills, and recent chats."""
    scan_params: JsonObject = {
        "workspace_root": str(options.workspace),
        "source": options.import_source,
    }
    scan = await client.call("code_import.scan", scan_params)
    if options.dry_run:
        if options.output_json:
            sys.stdout.write(json.dumps(scan, indent=2) + "\n")
            return 0
        _print_scan_preview(scan, ui)
        return 0

    mcps = cast(list[JsonObject], scan.get("mcp_servers") or [])
    skills = cast(list[JsonObject], scan.get("skills") or [])
    chats = cast(list[JsonObject], scan.get("chats") or [])
    mcp_ids = [str(item["id"]) for item in mcps if not item.get("already_imported")]
    skill_ids = [str(item["id"]) for item in skills if not item.get("already_imported")]
    chat_ids = [str(item["id"]) for item in chats if not item.get("already_imported")]
    if not (mcp_ids or skill_ids or chat_ids):
        if options.output_json:
            sys.stdout.write(
                json.dumps(
                    {
                        "imported": {"mcp_servers": 0, "skills": 0, "chats": 0},
                        "skipped": {
                            "mcp_servers": len(mcps),
                            "skills": len(skills),
                            "chats": len(chats),
                        },
                        "errors": [],
                        "imported_session_ids": [],
                    },
                    indent=2,
                )
                + "\n"
            )
            return 0
        ui.line("Nothing new to import from Claude Code, Codex, or Antigravity.")
        return 0

    result = await client.call(
        "code_import.apply",
        {
            "workspace_root": str(options.workspace),
            "source": options.import_source,
            "mcp_ids": mcp_ids,
            "skill_ids": skill_ids,
            "chat_ids": chat_ids,
        },
        keyed=True,
    )
    if options.output_json:
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
        return 0
    imp = cast(JsonObject, result.get("imported") or {})
    skp = cast(JsonObject, result.get("skipped") or {})
    errs = cast(list[JsonObject], result.get("errors") or [])
    ui.line(
        f"Imported {imp.get('mcp_servers', 0)} MCP servers, "
        f"{imp.get('skills', 0)} skills, {imp.get('chats', 0)} chats "
        f"(skipped {skp.get('mcp_servers', 0) + skp.get('skills', 0) + skp.get('chats', 0)})."
    )
    for err in errs:
        ui.line(f"  error [{err.get('category')}] {err.get('id')}: {err.get('message')}")
    return 0


async def run_repl(
    client: AtlasWsClient,
    session: JsonObject,
    options: CliOptions,
    io: TurnIO,
) -> int:
    """Run the interactive REPL loop for a bound Atlas Code session."""
    session_id = str(session["session_id"])
    models_info = await client.call("code_session.models", {"session_id": session_id})
    io.ui.banner(session, models_info)
    if options.prompt and options.prompt.strip():
        await run_turn(client, session_id, options.prompt.strip(), io)
    slash_ctx = SlashContext(client=client, session=session, ui=io.ui, read_line=io.read_line)
    while True:
        try:
            raw = await io.read_line("❯ ")
        except KeyboardInterrupt:
            io.ui.line()
            continue
        if raw is None:
            io.ui.line()
            return 0
        cleaned = raw.strip()
        if not cleaned:
            continue
        if cleaned.startswith("/"):
            outcome = await handle_slash(cleaned, slash_ctx)
            if outcome == "quit":
                return 0
            if isinstance(outcome, SubmitPrompt):
                await run_turn(client, slash_ctx.session_id, outcome.prompt, io)
            continue
        await run_turn(client, slash_ctx.session_id, cleaned, io)


async def run_cli(
    target: CliTarget,
    options: CliOptions,
    *,
    read_line: LineReader = _default_read_line,
) -> int:
    """Connect to the Atlas engine and run list, headless `-p`, or interactive REPL mode."""
    ui = TerminalRenderer(
        out=sys.stderr if options.output_json else sys.stdout,
        color=should_use_color(sys.stdout, no_color=options.no_color or options.output_json),
    )
    async with AtlasWsClient(target) as client:
        if options.run_import:
            return await run_import_cli(client, options, ui)
        if options.list_sessions:
            return await _run_list(client, options, ui)

        session = await open_or_resume_session(client, options)
        if options.print_mode:
            io = TurnIO(ui=ui, interactive=False, read_line=read_line)
            return await _run_print(client, str(session["session_id"]), options, io)
        io = TurnIO(ui=ui, interactive=True, read_line=read_line)
        return await run_repl(client, session, options, io)
