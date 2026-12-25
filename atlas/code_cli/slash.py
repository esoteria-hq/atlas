"""Mid-task slash commands for the interactive `atlas code` terminal session."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, cast

from atlas.code_cli.client import AtlasWsClient, JsonObject, RpcCallError
from atlas.code_cli.render import (
    TerminalRenderer,
    format_reviewer_label,
    format_writer_label,
    friendly_model_label,
)

type LineReader = Callable[[str], Awaitable[str | None]]


@dataclass(frozen=True)
class SubmitPrompt:
    """Slash command outcome requesting that the REPL submit a prompt turn."""

    prompt: str


type SlashOutcome = Literal["continue", "quit"] | SubmitPrompt

_VALID_EFFORTS = frozenset({"low", "medium", "high"})
_VALID_MODES = frozenset({"plan", "ask", "auto"})
_VALID_IMPORT_SOURCES = frozenset({"all", "claude", "codex", "antigravity"})
_HARNESS_ALIASES: dict[str, str] = {
    "atlas": "atlas",
    "atlas_code": "atlas",
    "claude": "claude_code",
    "claude-code": "claude_code",
    "claude_code": "claude_code",
    "codex": "codex",
    "agy": "antigravity",
    "antigravity": "antigravity",
    "pi": "pi",
}
_PR_UNAVAILABLE_MESSAGES: dict[str, str] = {
    "no_pr": "No pull request found for this branch.",
    "gh_missing": "GitHub CLI (`gh`) is not installed.",
    "gh_auth_required": "GitHub CLI is not authenticated (run `gh auth login`).",
    "not_git_repo": "Current workspace is not a git repository.",
    "unavailable": "Pull request status is unavailable for this workspace.",
}
SHIP_WORKFLOW_PROMPT = "\n".join(
    (
        "Ship the current changes on this branch:",
        "1. Check `git status` and `git diff` for bugs or leftover debug code, "
        "and run the relevant checks and tests.",
        "2. Stage and commit the clean changes with a clear commit message.",
        "3. Push the branch to origin.",
        "4. Open a draft pull request (or update the existing pull request) "
        "summarizing what changed and how it was verified.",
        "5. Report the pull request link and current CI check status.",
    )
)


def resolve_harness_alias(raw: str) -> str:
    """Resolve friendly CLI harness aliases (`claude`, `agy`, `atlas`) to canonical ids."""
    cleaned = raw.strip()
    return _HARNESS_ALIASES.get(cleaned.lower(), cleaned)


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
        outcome = await handler(arg, ctx)
    except RpcCallError as error:
        ctx.ui.line(f"Command failed: {error.message}")
        return "continue"
    return outcome if outcome is not None else "continue"


async def _cmd_help(_arg: str, ctx: SlashContext) -> None:
    lines = (
        "Atlas Code CLI commands:",
        "  /model [id|default]      List or switch writer model mid-task",
        "  /reviewer [id|auto|off]  List or switch Fusion reviewer (cross-family first)",
        "  /harness [id]            List or switch coding harness (atlas, claude, codex, agy)",
        "  /effort [low|medium|high|default]  Set reasoning effort",
        "  /mode [plan|ask|auto]    Switch approval mode",
        "  /device [name|id|local]  List or switch local / SSH execution machine",
        "  /diff [--staged]         Show live git diff for this workspace",
        "  /pr                      Show branch PR, CI check status, and review threads",
        "  /ship [notes]            Check diff, run tests, commit, push, and open a draft PR",
        "  /status                  Show git status and active session settings",
        "  /checkpoints             List saved turn checkpoints",
        "  /restore <checkpoint_id> Restore workspace to a saved checkpoint",
        "  /sessions                List recent Atlas Code sessions",
        "  /import [all|claude|codex|antigravity] [--dry-run]  Import MCP servers, skills, chats",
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
    suggested = friendly_model_label(str(catalog.get("suggested_advisor_model") or ""), catalog)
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
    harness = str(ctx.session.get("harness") or "atlas")
    ctx.ui.line(f"Workspace: {ctx.session.get('workspace_root')}  (branch: {branch or 'detached'})")
    writer = format_writer_label(ctx.session)
    reviewer = format_reviewer_label(ctx.session)
    ctx.ui.line(
        f"Session: {ctx.session_id}  ·  Harness: {harness}  ·  "
        f"Mode: {ctx.session.get('approval_mode')}  ·  "
        f"Writer: {writer}  ·  "
        f"Reviewer: {reviewer}"
    )
    if not files:
        ctx.ui.line("Working tree clean.")
        return
    for item in files[:30]:
        ctx.ui.line(f"  {item.get('status', 'M')} {item.get('path', '')}")


def _find_harness(harnesses: list[JsonObject], target_id: str, raw: str) -> JsonObject | None:
    target_low = target_id.lower()
    raw_low = raw.strip().lower()
    for item in harnesses:
        if str(item.get("id") or "").lower() == target_low:
            return item
    for item in harnesses:
        if str(item.get("name") or "").lower() == raw_low:
            return item
    return None


def _render_harness_list(harnesses: list[JsonObject], current: str, ui: TerminalRenderer) -> None:
    visible = [
        item
        for item in harnesses
        if not str(item.get("id") or "").startswith("acp:")
        or bool(item.get("installed"))
        or str(item.get("id") or "") == current
    ]
    if not visible:
        ui.line("No coding harnesses available.")
        return
    ui.line("Available coding harnesses:")
    for item in visible:
        hid = str(item.get("id") or "")
        name = str(item.get("name") or hid)
        mark = "*" if hid == current else " "
        status = "ready" if item.get("installed") else "not installed"
        ui.line(f" {mark} {hid:<14} {name}  [{status}]")
    ui.line("  Switch with: /harness <id>  (aliases: atlas, claude, codex, agy)")


async def _cmd_harness(arg: str, ctx: SlashContext) -> None:
    res = await ctx.client.call("code_session.harnesses", {"session_id": ctx.session_id})
    harnesses = cast(list[JsonObject], res.get("harnesses") or [])
    current = str(ctx.session.get("harness") or "atlas")
    if not arg:
        _render_harness_list(harnesses, current, ctx.ui)
        return

    target = resolve_harness_alias(arg)
    matched = _find_harness(harnesses, target, arg)
    if matched is None:
        ctx.ui.line(f"Unknown harness {arg!r}. Run /harness to list available harnesses.")
        return
    target_id = str(matched.get("id") or target)
    target_name = str(matched.get("name") or target_id)
    if not matched.get("installed") and target_id != "atlas":
        cmd = str(matched.get("command") or target_id)
        ctx.ui.line(
            f"Harness {target_name} ({target_id}) is not installed locally (missing `{cmd}`)."
        )
        return
    await ctx.update_session({"harness": target_id})
    ctx.ui.line(
        f"Switched coding harness to {target_name} ({target_id}). "
        "Conversation context hands over automatically."
    )


def _failure_excerpt_lines(raw_log: object) -> list[str]:
    if not isinstance(raw_log, str) or not raw_log.strip():
        return []
    lines = [
        line.strip()
        for line in raw_log.splitlines()
        if line.strip() and line.strip() != "...(truncated)"
    ]
    return [line[:120] + ("…" if len(line) > 120 else "") for line in lines[-3:]]


def _render_pr_checks(checks: list[JsonObject], ui: TerminalRenderer) -> None:
    if not checks:
        ui.line("  CI:     no checks reported")
        return
    counts = {"pass": 0, "fail": 0, "pending": 0, "neutral": 0}
    failing: list[JsonObject] = []
    for check in checks:
        bucket = str(check.get("state") or "pending")
        if bucket in counts:
            counts[bucket] += 1
        if bucket == "fail":
            failing.append(check)
    parts = [
        f"{counts['pass']} passed",
        f"{counts['fail']} failed",
        f"{counts['pending']} pending",
    ]
    if counts["neutral"]:
        parts.append(f"{counts['neutral']} skipped")
    ui.line(f"  CI:     {' · '.join(parts)}")
    for check in failing[:8]:
        cname = str(check.get("name") or "check")
        conclusion = str(check.get("conclusion") or "failure")
        ui.line(f"    ✗ {cname} ({conclusion})")
        for excerpt in _failure_excerpt_lines(check.get("failed_log")):
            ui.line(f"      │ {excerpt}")


def _render_pr_status(res: JsonObject, fallback_branch: str, ui: TerminalRenderer) -> None:
    status = str(res.get("status") or "unavailable")
    branch = str(res.get("branch") or fallback_branch or "")
    detail = str(res.get("detail") or "").strip()
    pr_raw = res.get("pr")
    if status != "ok" or not isinstance(pr_raw, dict):
        if status == "no_pr" and branch:
            ui.line(f"No pull request open for branch {branch}. Run /ship to push and open one.")
            return
        ui.line(detail or _PR_UNAVAILABLE_MESSAGES.get(status, "Pull request status unavailable."))
        return

    pr = cast(JsonObject, pr_raw)
    number = pr.get("number")
    state = str(pr.get("state") or ("draft" if pr.get("is_draft") else "open")).upper()
    title = str(pr.get("title") or "")
    url = str(pr.get("url") or "")
    head = str(pr.get("head_branch") or branch)
    base = str(pr.get("base_branch") or res.get("default_base_branch") or "main")
    ui.line(f"PR #{number} [{state}] {title}")
    ui.line(f"  Branch: {head} -> {base}")
    if url:
        ui.line(f"  URL:    {url}")
    _render_pr_checks(cast(list[JsonObject], res.get("checks") or []), ui)
    threads = cast(list[JsonObject], res.get("threads") or [])
    unresolved = sum(1 for thread in threads if not thread.get("is_resolved"))
    noun = "thread" if unresolved == 1 else "threads"
    ui.line(f"  Review: {unresolved} unresolved {noun} ({len(threads)} total)")


async def _cmd_pr(_arg: str, ctx: SlashContext) -> None:
    res = await ctx.client.call(
        "code_pr.status",
        {"session_id": ctx.session_id, "include_logs": True},
    )
    _render_pr_status(res, str(ctx.session.get("branch") or ""), ctx.ui)


async def _cmd_ship(arg: str, ctx: SlashContext) -> SubmitPrompt:
    prompt = (
        f"{SHIP_WORKFLOW_PROMPT}\n\nAdditional instructions: {arg}" if arg else SHIP_WORKFLOW_PROMPT
    )
    ctx.ui.line("Submitting /ship workflow to active harness...")
    return SubmitPrompt(prompt=prompt)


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
        elif low in _VALID_IMPORT_SOURCES:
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
        ctx.ui.line("Usage: /import [all|claude|codex|antigravity] [--dry-run]")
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
        ctx.ui.line(
            "No MCP servers, skills, or recent chats found in Claude Code, Codex, or Antigravity."
        )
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


type _SlashFn = Callable[[str, SlashContext], Awaitable[SlashOutcome | None]]

_COMMANDS: dict[str, _SlashFn] = {
    "/help": _cmd_help,
    "/model": _cmd_model,
    "/reviewer": _cmd_reviewer,
    "/harness": _cmd_harness,
    "/effort": _cmd_effort,
    "/mode": _cmd_mode,
    "/device": _cmd_device,
    "/diff": _cmd_diff,
    "/pr": _cmd_pr,
    "/ship": _cmd_ship,
    "/status": _cmd_status,
    "/checkpoints": _cmd_checkpoints,
    "/restore": _cmd_restore,
    "/sessions": _cmd_sessions,
    "/import": _cmd_import,
}
