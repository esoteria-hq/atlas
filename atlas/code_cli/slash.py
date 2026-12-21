"""Mid-task slash commands for the interactive `atlas code` terminal session."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, cast

from atlas.code_cli.client import AtlasWsClient, JsonObject, RpcCallError
from atlas.code_cli.render import TerminalRenderer

type LineReader = Callable[[str], Awaitable[str | None]]
type SlashOutcome = Literal["continue", "quit"]

_VALID_EFFORTS = frozenset({"low", "medium", "high"})
_VALID_MODES = frozenset({"plan", "ask", "auto"})


@dataclass
class SlashContext:
    """Live session handle passed to every slash command handler."""

    client: AtlasWsClient
    session: JsonObject
    ui: TerminalRenderer
    read_line: LineReader

    @property
    def session_id(self) -> str:
        return str(self.session.get("session_id") or "")

    async def update_session(self, patch: JsonObject) -> JsonObject:
        res = await self.client.call(
            "code_session.update",
            {"session_id": self.session_id, **patch},
            keyed=True,
        )
        updated = res.get("session")
        if isinstance(updated, dict):
            self.session = cast(JsonObject, updated)
        return self.session


async def handle_slash(raw: str, ctx: SlashContext) -> SlashOutcome:
    """Execute one `/command ...` line and return whether the REPL should continue or quit."""
    parts = raw.strip().split(None, 1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/quit", "/exit", "/q"):
        return "quit"
    handler = _COMMANDS.get(cmd)
    if handler is None:
        ctx.ui.line(f"Unknown command {cmd!r}. Type /help for available commands.")
        return "continue"
    try:
        await handler(arg, ctx)
    except RpcCallError as error:
        ctx.ui.line(f"Command failed: {error.message}")
    return "continue"


async def _cmd_help(_arg: str, ctx: SlashContext) -> None:
    lines = (
        "Atlas Code CLI commands:",
        "  /model [id|default]      List or switch writer model mid-task",
        "  /reviewer [id|auto|off]  List or switch Fusion reviewer (cross-family first)",
        "  /effort [low|medium|high|default]  Set reasoning effort",
        "  /mode [plan|ask|auto]    Switch approval mode",
        "  /device [name|id|local]  List or switch local / SSH execution machine",
        "  /diff [--staged]         Show live git diff for this workspace",
        "  /status                  Show git status and active session settings",
        "  /checkpoints             List saved turn checkpoints",
        "  /restore <checkpoint_id> Restore workspace to a saved checkpoint",
        "  /sessions                List recent Atlas Code sessions",
        "  /import [all|claude|codex] [--dry-run]  Import MCP servers, skills, and chats",
        "  /quit                    Exit CLI (session stays saved on engine)",
    )
    for line in lines:
        ctx.ui.line(line)


async def _cmd_model(arg: str, ctx: SlashContext) -> None:
    if arg:
        if arg.lower() in ("default", "clear", "reset"):
            await ctx.update_session({"clear_model_override": True})
            ctx.ui.line("Writer model reset to default.")
            return
        await ctx.update_session({"model_override": arg})
        ctx.ui.line(f"Writer model switched to {arg} (conversation context kept).")
        return

    catalog = await ctx.client.call("code_session.models", {"session_id": ctx.session_id})
    models = cast(list[JsonObject], catalog.get("models") or [])
    current = str(ctx.session.get("model_override") or "")
    default_label = str(catalog.get("default_label") or "Profile default")
    default_src = str(catalog.get("default_source_label") or "")

    ctx.ui.line("Available writer models:")
    ctx.ui.line(f"  0) Default: {default_label}" + (f" [{default_src}]" if default_src else ""))
    for idx, item in enumerate(models, start=1):
        mark = "*" if current and current.lower() == str(item.get("id", "")).lower() else " "
        label = item.get("label")
        mid = item.get("id")
        src = item.get("source_label")
        ctx.ui.line(f" {mark}{idx}) {label} ({mid})  [{src}]")

    picked = await ctx.read_line("Pick number, model id, or Enter to cancel: ")
    if not picked or not picked.strip():
        return
    choice = picked.strip()
    if choice == "0" or choice.lower() == "default":
        await ctx.update_session({"clear_model_override": True})
        ctx.ui.line("Writer model reset to default.")
        return
    if choice.isdigit() and 1 <= int(choice) <= len(models):
        model_id = str(models[int(choice) - 1]["id"])
    else:
        model_id = choice
    await ctx.update_session({"model_override": model_id})
    ctx.ui.line(f"Writer model switched to {model_id}.")


def _writer_family(session: JsonObject, catalog: JsonObject) -> str:
    writer_id = str(session.get("model_override") or catalog.get("default_model") or "").lower()
    if "claude" in writer_id or writer_id.startswith("anthropic/"):
        return "claude"
    if writer_id.startswith(("gpt-", "o1", "o3", "o4")):
        return "openai"
    if "gemini" in writer_id:
        return "gemini"
    if "deepseek" in writer_id:
        return "deepseek"
    if "kimi" in writer_id or "moonshot" in writer_id:
        return "kimi"
    return "other"


async def _cmd_reviewer(arg: str, ctx: SlashContext) -> None:
    if arg:
        low = arg.lower()
        if low in ("off", "none", "clear"):
            await ctx.update_session({"clear_advisor_model": True})
            ctx.ui.line("Fusion reviewer turned off.")
            return
        target = "auto" if low == "auto" else arg
        await ctx.update_session({"advisor_model": target})
        ctx.ui.line(f"Fusion reviewer set to {target}.")
        return

    catalog = await ctx.client.call("code_session.models", {"session_id": ctx.session_id})
    models = cast(list[JsonObject], catalog.get("models") or [])
    writer_fam = _writer_family(ctx.session, catalog)
    sorted_models = sorted(
        models,
        key=lambda item: (
            0 if item.get("family") not in (writer_fam, "other") and writer_fam != "other" else 1
        ),
    )
    suggested = str(catalog.get("suggested_advisor_model") or "")
    ctx.ui.line("Available Fusion reviewers (cross-family first):")
    ctx.ui.line(f"  0) Auto (Fusion){f' · {suggested}' if suggested else ''}")
    ctx.ui.line("  off) Disable reviewer")
    for idx, item in enumerate(sorted_models, start=1):
        cross = item.get("family") not in (writer_fam, "other") and writer_fam != "other"
        tag = f"Fusion · {item.get('source_label')}" if cross else str(item.get("source_label"))
        ctx.ui.line(f"  {idx}) {item.get('label')} ({item.get('id')})  [{tag}]")

    picked = await ctx.read_line("Pick number, 'auto', 'off', model id, or Enter to cancel: ")
    if not picked or not picked.strip():
        return
    choice = picked.strip()
    if choice.lower() in ("off", "none"):
        await ctx.update_session({"clear_advisor_model": True})
        ctx.ui.line("Fusion reviewer turned off.")
        return
    if choice in ("0", "auto"):
        await ctx.update_session({"advisor_model": "auto"})
        ctx.ui.line("Fusion reviewer set to Auto.")
        return
    if choice.isdigit() and 1 <= int(choice) <= len(sorted_models):
        model_id = str(sorted_models[int(choice) - 1]["id"])
    else:
        model_id = choice
    await ctx.update_session({"advisor_model": model_id})
    ctx.ui.line(f"Fusion reviewer set to {model_id}.")


async def _cmd_effort(arg: str, ctx: SlashContext) -> None:
    low = arg.lower()
    if low in ("default", "clear", "reset"):
        await ctx.update_session({"clear_effort_override": True})
        ctx.ui.line("Reasoning effort reset to default.")
        return
    if low in _VALID_EFFORTS:
        await ctx.update_session({"effort_override": low})
        ctx.ui.line(f"Reasoning effort set to {low}.")
        return
    ctx.ui.line("Usage: /effort low | medium | high | default")


async def _cmd_mode(arg: str, ctx: SlashContext) -> None:
    low = arg.lower()
    if low in _VALID_MODES:
        await ctx.update_session({"approval_mode": low})
        ctx.ui.line(f"Approval mode set to {low}.")
        return
    ctx.ui.line("Usage: /mode plan | ask | auto")


async def _cmd_device(arg: str, ctx: SlashContext) -> None:
    listing = await ctx.client.call("code_device.list", {})
    devices = cast(list[JsonObject], listing.get("devices") or [])
    ssh_hosts = cast(list[JsonObject], listing.get("ssh_hosts") or [])

    if arg:
        await _apply_device_choice(arg, devices, ssh_hosts, ctx)
        return

    ctx.ui.line("Connected machines:")
    for idx, dev in enumerate(devices, start=1):
        status = "online" if dev.get("online") else "offline"
        ctx.ui.line(f"  {idx}) {dev.get('name')} ({dev.get('kind')}, {status})")
    if ssh_hosts:
        ctx.ui.line("SSH hosts from ~/.ssh/config:")
        for host in ssh_hosts:
            alias = host.get("alias") or host.get("hostname") or ""
            hostname = host.get("hostname") or ""
            status = ", connected" if host.get("connected") else ""
            ctx.ui.line(f"  ssh:{alias} ({hostname}{status})")

    picked = await ctx.read_line("Pick number, device name, 'local', or ssh:<host>: ")
    if picked and picked.strip():
        await _apply_device_choice(picked.strip(), devices, ssh_hosts, ctx)


async def _apply_device_choice(
    choice: str,
    devices: list[JsonObject],
    ssh_hosts: list[JsonObject],
    ctx: SlashContext,
) -> None:
    low = choice.lower()
    if low == "local":
        await ctx.update_session({"clear_device_id": True})
        ctx.ui.line("Switched execution machine to This computer.")
        return
    if low.startswith("ssh:"):
        host = choice[4:].strip()
        connected = await ctx.client.call("code_device.connect_ssh", {"host": host}, keyed=True)
        dev = cast(JsonObject, connected.get("device") or {})
        dev_id = dev.get("device_id")
        if isinstance(dev_id, str) and dev_id:
            await ctx.update_session({"device_id": dev_id})
            ctx.ui.line(f"Connected and switched to SSH machine {dev.get('name') or host}.")
        return
    selected: JsonObject | None = None
    if choice.isdigit() and 1 <= int(choice) <= len(devices):
        selected = devices[int(choice) - 1]
    else:
        for dev in devices:
            if low in (str(dev.get("device_id") or "").lower(), str(dev.get("name") or "").lower()):
                selected = dev
                break
    if selected is None:
        if any(
            low in (str(h.get("alias") or "").lower(), str(h.get("hostname") or "").lower())
            for h in ssh_hosts
        ):
            await _apply_device_choice(f"ssh:{choice}", devices, ssh_hosts, ctx)
            return
        ctx.ui.line(f"Unknown device {choice!r}. Run /device to list available machines.")
        return
    dev_id = selected.get("device_id")
    if dev_id is None:
        await ctx.update_session({"clear_device_id": True})
    else:
        await ctx.update_session({"device_id": str(dev_id)})
    ctx.ui.line(f"Switched execution machine to {selected.get('name') or 'This computer'}.")


async def _cmd_diff(arg: str, ctx: SlashContext) -> None:
    staged = "--staged" in arg.split()
    res = await ctx.client.call(
        "code_git.diff",
        {"session_id": ctx.session_id, "staged": staged},
    )
    ctx.ui.diff(str(res.get("diff") or ""))


async def _cmd_status(_arg: str, ctx: SlashContext) -> None:
    res = await ctx.client.call("code_git.status", {"session_id": ctx.session_id})
    branch = str(res.get("branch") or ctx.session.get("branch") or "")
    files = cast(list[JsonObject], res.get("files") or [])
    ctx.ui.line(f"Workspace: {ctx.session.get('workspace_root')}  (branch: {branch or 'detached'})")
    ctx.ui.line(
        f"Session: {ctx.session_id}  ·  Mode: {ctx.session.get('approval_mode')}  ·  "
        f"Writer: {ctx.session.get('model_override') or 'default'}  ·  "
        f"Reviewer: {ctx.session.get('advisor_model') or 'off'}"
    )
    if not files:
        ctx.ui.line("Working tree clean.")
        return
    for item in files[:30]:
        ctx.ui.line(f"  {item.get('status', 'M')} {item.get('path', '')}")


async def _cmd_checkpoints(_arg: str, ctx: SlashContext) -> None:
    res = await ctx.client.call("code_session.checkpoints", {"session_id": ctx.session_id})
    items = cast(list[JsonObject], res.get("checkpoints") or [])
    if not items:
        ctx.ui.line("No turn checkpoints recorded yet.")
        return
    ctx.ui.line("Turn checkpoints (newest first):")
    for cp in items[:15]:
        ctx.ui.line(f"  {cp.get('checkpoint_id')}  {cp.get('label') or '(turn)'}")


async def _cmd_restore(arg: str, ctx: SlashContext) -> None:
    if not arg:
        ctx.ui.line("Usage: /restore <checkpoint_id>  (run /checkpoints to list ids)")
        return
    res = await ctx.client.call(
        "code_session.restore_checkpoint",
        {"session_id": ctx.session_id, "checkpoint_id": arg},
        keyed=True,
    )
    ctx.ui.line(str(res.get("summary") or f"Restored checkpoint {arg}."))


async def _cmd_sessions(_arg: str, ctx: SlashContext) -> None:
    res = await ctx.client.call("code_session.list", {"limit": 15})
    items = cast(list[JsonObject], res.get("sessions") or [])
    if not items:
        ctx.ui.line("No Atlas Code sessions found.")
        return
    for item in items:
        sid = str(item.get("session_id") or "")
        repo = str(item.get("repo") or item.get("workspace_root") or "")
        title = str(item.get("title") or "(untitled)")
        mark = "*" if sid == ctx.session_id else " "
        ctx.ui.line(f" {mark} {sid}  {repo}  —  {title}")


def _parse_import_arg(arg: str) -> tuple[str, bool] | None:
    source = "all"
    dry_run = False
    for token in arg.split():
        low = token.lower()
        if low in ("--dry-run", "dry-run"):
            dry_run = True
        elif low in ("all", "claude", "codex"):
            source = low
        else:
            return None
    return source, dry_run


def _render_import_scan(
    scan: JsonObject, ui: TerminalRenderer
) -> tuple[list[str], list[str], list[str]]:
    mcps = cast(list[JsonObject], scan.get("mcp_servers") or [])
    skills = cast(list[JsonObject], scan.get("skills") or [])
    chats = cast(list[JsonObject], scan.get("chats") or [])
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
            ui.line(f"  - {item.get('title')} ({item.get('source')}){tag}")
    mcp_ids = [str(item["id"]) for item in mcps if not item.get("already_imported")]
    skill_ids = [str(item["id"]) for item in skills if not item.get("already_imported")]
    chat_ids = [str(item["id"]) for item in chats if not item.get("already_imported")]
    return mcp_ids, skill_ids, chat_ids


async def _cmd_import(arg: str, ctx: SlashContext) -> None:
    parsed = _parse_import_arg(arg)
    if parsed is None:
        ctx.ui.line("Usage: /import [all|claude|codex] [--dry-run]")
        return
    source, dry_run = parsed
    scan_params: JsonObject = {"source": source}
    workspace = ctx.session.get("workspace_root")
    if isinstance(workspace, str) and workspace:
        scan_params["workspace_root"] = workspace
    scan = await ctx.client.call("code_import.scan", scan_params)
    mcp_ids, skill_ids, chat_ids = _render_import_scan(scan, ctx.ui)
    total_found = (
        len(cast(list[JsonObject], scan.get("mcp_servers") or []))
        + len(cast(list[JsonObject], scan.get("skills") or []))
        + len(cast(list[JsonObject], scan.get("chats") or []))
    )
    if total_found == 0:
        ctx.ui.line("No MCP servers, skills, or recent chats found in Claude Code or Codex.")
        return
    if dry_run:
        return
    if not (mcp_ids or skill_ids or chat_ids):
        ctx.ui.line("All discovered items are already imported.")
        return
    answer = await ctx.read_line("Import new items into Atlas? [Y/n]: ")
    if answer is not None and answer.strip().lower() in ("n", "no"):
        ctx.ui.line("Import cancelled.")
        return
    apply_params: JsonObject = {
        **scan_params,
        "mcp_ids": mcp_ids,
        "skill_ids": skill_ids,
        "chat_ids": chat_ids,
    }
    res = await ctx.client.call("code_import.apply", apply_params, keyed=True)
    imp = cast(JsonObject, res.get("imported") or {})
    skp = cast(JsonObject, res.get("skipped") or {})
    errs = cast(list[JsonObject], res.get("errors") or [])
    ctx.ui.line(
        f"Imported {imp.get('mcp_servers', 0)} MCP servers, "
        f"{imp.get('skills', 0)} skills, {imp.get('chats', 0)} chats "
        f"(skipped {skp.get('mcp_servers', 0) + skp.get('skills', 0) + skp.get('chats', 0)})."
    )
    for err in errs:
        ctx.ui.line(f"  error [{err.get('category')}] {err.get('id')}: {err.get('message')}")


type _SlashFn = Callable[[str, SlashContext], Awaitable[None]]

_COMMANDS: dict[str, _SlashFn] = {
    "/help": _cmd_help,
    "/model": _cmd_model,
    "/reviewer": _cmd_reviewer,
    "/effort": _cmd_effort,
    "/mode": _cmd_mode,
    "/device": _cmd_device,
    "/diff": _cmd_diff,
    "/status": _cmd_status,
    "/checkpoints": _cmd_checkpoints,
    "/restore": _cmd_restore,
    "/sessions": _cmd_sessions,
    "/import": _cmd_import,
}
