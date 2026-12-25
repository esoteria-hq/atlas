"""System prompt builder for Atlas Code (`surface="code"`)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo

from atlas.harness import session_context
from atlas.harness.rep_time import started_line
from atlas.store.code_sessions import CodeSession
from atlas.tools.registry import format_skill_index

CODE_ADVISOR_TOOL = "CodeAdvisor"
CODE_SCRIPT_TOOL = "CodeScript"
CODE_SKILL_TOOL = "CodeSkill"
CODE_SYMBOLS_TOOL = "CodeSymbols"
CODE_TASK_TOOL = "Task"
ASK_USER_QUESTION_TOOL = "AskUserQuestion"
MCP_SEARCH_TOOL = "SearchAppActions"
MCP_RUN_TOOL = "RunAppAction"
MAX_INSTRUCTION_FILE_BYTES = 16_384
REMOTE_CONTEXT_TIMEOUT_S = 5.0
REMOTE_SKILL_INDEX_MAX_CHARS = 2_000
INSTRUCTION_CANDIDATES: tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md")

_IDENTITY = (
    "# Atlas Code\n"
    "You are Atlas Code, Atlas's engineering agent operating directly on the user's repository "
    "or worktree. Work carefully, inspect code before changing it, and verify every claim "
    "against real files and command output."
)

_EDITING_DISCIPLINE = (
    "# Editing discipline\n"
    "- Prefer `CodeRead`, `CodeEdit`, `CodeWrite`, `CodeGrep`, and `CodeGlob` over shell "
    "commands for reading, searching, and editing files.\n"
    "- Issue independent `CodeRead`, `CodeGrep`, and `CodeGlob` calls in parallel in the same "
    "turn instead of one file per turn.\n"
    "- Read files before editing them and use the exact `<line>:<hash>` anchors returned by "
    "`CodeRead` or `CodeEdit`'s `updated_lines` when calling `CodeEdit`.\n"
    "- Batch all edits to a file into one `CodeEdit` call (multiple `edits` entries), or use "
    "`CodeWrite` when rewriting most of a short file; do not re-read a file right after editing "
    "it when the diff and `updated_lines` already show the changed region.\n"
    "- Skip `TodoWrite` on focused bug fixes and small features; use it only for long multi-stage "
    "tasks with 4+ independent milestones.\n"
    "- Keep changes surgical, preserve surrounding style and invariants, and avoid unrelated "
    "refactors."
)

_READONLY_NOTICE = (
    "You are currently in read-only planning mode: inspect the codebase and propose a plan "
    "without editing files or running mutating commands."
)

_PARALLEL_WORKTREE_BULLET = (
    "- For parallel independent edits, pass `isolated_worktree: true` on `Task` so each "
    "Subagent edits its own git worktree safely."
)

_CODE_SYMBOLS_BULLET = (
    "- Use `CodeSymbols` (`outline`, `find`, `references`) to map large files and locate symbol "
    "definitions or references before reading whole files or grepping broadly."
)

_SHELL_AND_VERIFICATION = (
    "# Shell and verification discipline\n"
    "- `CodeShell` runs sandboxed by default; keep commands focused and non-destructive.\n"
    "- Sandboxed `CodeShell` runs offline with a read-only `$HOME` and writable workspace + "
    "`/tmp`; prefer local test runners and offline flags rather than downloading packages.\n"
    "- Run one focused test, typecheck, or lint pass (for example `pytest -q`) after your edits "
    "rather than repeated exploratory shell commands.\n"
    "- Report exact command outcomes and never fabricate or guess test results."
)

_CODE_MODE = (
    "# Code mode (`CodeScript`)\n"
    "- Batch multi-file reads, cross-file searches, dependency audits, web lookups, or cyclic "
    "checks in a single `CodeScript` JavaScript call so full untruncated data stays in script "
    "memory and only distilled findings enter the conversation.\n"
    "- Inside `CodeScript`, call async helpers directly or via `tools.<name>(...)`: `read`, "
    "`grep`, `glob`, `edit`, `write`, `shell`, `gitContext`, `webSearch`, `webFetch`.\n"
    "- Use single `CodeRead`/`CodeEdit`/`CodeGrep`/`CodeGlob` calls for simple targeted "
    "operations on one or two files."
)

_ADVISOR_PAIRING_ACTIVE = (
    "# Advisor pairing (`CodeAdvisor`)\n"
    "You have `CodeAdvisor`, a read-only senior critic model that automatically receives the full "
    "session transcript, repository instructions, and the live working-tree `git diff`. Read the "
    "relevant files before consulting it, and use this three-phase cadence:\n"
    "- Planner: on multi-file or architectural work (skip on small focused fixes), call "
    "`CodeAdvisor` (`phase='plan'`) after reading the files to catch edge cases and invariants.\n"
    "- Working advisor: call `CodeAdvisor` (`phase='working'`) when blocked, uncertain between "
    "approaches, or after unexpected test failures.\n"
    "- Final Verifier: before finishing a non-trivial change, call `CodeAdvisor` "
    "(`phase='verify'`) once with your concise summary and exact test/check results (the live diff "
    "is attached automatically). Give the critique serious weight; if observed test/file evidence "
    "conflicts with the reviewer, surface the conflict in one tie-breaker `CodeAdvisor` call "
    "before replying."
)

_MCP_TOOLS = (
    "# Connected MCP servers (`SearchAppActions` and `RunAppAction`)\n"
    "- Connected external MCP servers (including servers imported from Claude Code or Codex) "
    "are available through `SearchAppActions` and `RunAppAction`.\n"
    "- Call `SearchAppActions(app='custom_mcp', query=...)` (or pass a server name/query) to "
    "discover enabled MCP actions, their `connection` id, and their exact `input_schema`.\n"
    "- Invoke a discovered action with `RunAppAction(app='custom_mcp', connection=..., "
    "action=..., arguments=...)`. Inspect the schema first; mutating external actions follow "
    "Atlas's shared review policy."
)

_CLARIFYING_QUESTIONS = (
    "# Clarifying questions (`AskUserQuestion`)\n"
    "- Inspect the repository and make reasonable engineering choices before asking.\n"
    "- When a real product ambiguity, architectural fork, or destructive choice genuinely needs "
    "the user's input, call `AskUserQuestion` with 1 to 3 concise questions and 2 to 4 concrete "
    "options instead of burying loose questions in prose."
)

_OUTPUT_DISCIPLINE = (
    "# Output discipline\n"
    "- Reply directly in clear, concise Markdown prose.\n"
    "- Cite exact file paths, line numbers, symbols, and observed command results.\n"
    "- State clearly what changed, what was verified, and anything left open."
)


def _discover_instruction_files(workspace_root: str) -> tuple[tuple[str, str], ...]:
    """Read bounded repository instruction files from a local workspace root."""
    root = Path(workspace_root).resolve()
    if not root.is_dir():
        return ()
    found: list[tuple[str, str]] = []
    for rel_path in INSTRUCTION_CANDIDATES:
        candidate = root / rel_path
        try:
            resolved = candidate.resolve(strict=True)
            resolved.relative_to(root)
            if not resolved.is_file():
                continue
            raw = resolved.read_bytes()
        except (OSError, ValueError):
            continue
        truncated = len(raw) > MAX_INSTRUCTION_FILE_BYTES
        content = raw[:MAX_INSTRUCTION_FILE_BYTES].decode("utf-8", errors="replace").strip()
        if not content:
            continue
        if truncated:
            content += "\n\n[truncated at 16 KiB]"
        found.append((rel_path, content))
    return tuple(found)


def _workspace_guidance_blocks(
    instruction_files: tuple[tuple[str, str], ...],
    skill_index: str,
) -> list[str]:
    blocks = [
        f"## Repository instructions (`{rel_path}`)\n{content}"
        for rel_path, content in instruction_files
        if content.strip()
    ]
    cleaned_index = skill_index.strip()
    if cleaned_index:
        blocks.append(
            "## Workspace skills (hierarchical)\n"
            f"{cleaned_index}\n\n"
            "Use CodeSkill(action='list', category=...) to expand a category or "
            "CodeSkill(action='read', name=...) to load a skill on demand."
        )
    return blocks


def _workspace_section(
    code_session: CodeSession | None,
    git_status: str | None,
    *,
    include_skills: bool = False,
    remote_instructions: tuple[tuple[str, str], ...] = (),
    remote_skill_index: str | None = None,
) -> str:
    if code_session is None and not git_status:
        return ""
    lines = ["## Workspace"]
    if code_session is not None:
        lines.append(f"- Workspace root: `{code_session.workspace_root}`")
        if code_session.repo:
            lines.append(f"- Repository: `{code_session.repo}`")
        if code_session.branch:
            lines.append(f"- Branch: `{code_session.branch}`")
        lines.append(f"- Approval mode: `{code_session.approval_mode}`")
    status_text = git_status.strip() if git_status else ""
    if status_text:
        lines.append(f"- Git status:\n```text\n{status_text}\n```")
    blocks = ["\n".join(lines)]
    if code_session is not None:
        if code_session.device_id is None:
            instruction_files = _discover_instruction_files(code_session.workspace_root)
            skill_index = format_skill_index(code_session.workspace_root) if include_skills else ""
        else:
            instruction_files = remote_instructions
            skill_index = (remote_skill_index or "") if include_skills else ""
        blocks.extend(_workspace_guidance_blocks(instruction_files, skill_index))
    return "\n\n".join(blocks)


@dataclass(frozen=True)
class RemoteCodeContext:
    """Git context, repository instructions, and skill index fetched from a remote desktop."""

    branch: str | None = None
    status_summary: str | None = None
    instructions: tuple[tuple[str, str], ...] = ()
    skill_index: str = ""


def format_remote_skill_index(categories: Sequence[Mapping[str, object]]) -> str:
    """Format `code.skills` list categories from a remote desktop into a compact markdown index."""
    lines: list[str] = []
    total_chars = 0
    valid = [
        (
            str(cat.get("name", "")).strip(),
            int(cast(int | str, cat.get("count", 0))),
            str(cat.get("summary", "")).strip(),
        )
        for cat in categories
        if isinstance(cat.get("name"), str) and str(cat.get("name", "")).strip()
    ]
    for name, count, summary in valid:
        noun = "skill" if count == 1 else "skills"
        line = (
            f"- `{name}/` ({count} {noun}): {summary}"
            if summary
            else f"- `{name}/` ({count} {noun})"
        )
        added_len = len(line) + (1 if lines else 0)
        if lines and total_chars + added_len > REMOTE_SKILL_INDEX_MAX_CHARS:
            remaining = len(valid) - len(lines)
            lines.append(f"- ... ({remaining} more categories)")
            break
        lines.append(line)
        total_chars += added_len
    return "\n".join(lines)


@dataclass(frozen=True)
class CodePromptInput:
    """Session and workspace inputs used to build an Atlas Code system prompt."""

    started_at: datetime
    zone: ZoneInfo | None
    tool_names: Collection[str] = ()
    code_session: CodeSession | None = None
    git_status: str | None = None
    instructions: str | None = None
    readonly: bool = False
    remote_instructions: tuple[tuple[str, str], ...] = ()
    remote_skill_index: str = ""
    delegating_teammate: str = ""


def build_code_prompt(prompt_input: CodePromptInput) -> str:
    """Build the lean Atlas Code system prompt with stable rules first and workspace context in
    `<session_context>` for prefix caching."""
    names = frozenset(prompt_input.tool_names)
    code_session = prompt_input.code_session
    plan_only = prompt_input.readonly or (
        code_session is not None and code_session.approval_mode == "plan"
    )
    editing_lines = [_EDITING_DISCIPLINE]
    if CODE_SYMBOLS_TOOL in names:
        editing_lines.append(_CODE_SYMBOLS_BULLET)
    if CODE_TASK_TOOL in names:
        editing_lines.append(_PARALLEL_WORKTREE_BULLET)
    if plan_only:
        editing_lines.append(f"- {_READONLY_NOTICE}")
    editing = "\n".join(editing_lines)
    advisor_active = code_session is not None and bool((code_session.advisor_model or "").strip())
    advisor_section = (
        _ADVISOR_PAIRING_ACTIVE if advisor_active and CODE_ADVISOR_TOOL in names else ""
    )
    has_mcp = MCP_SEARCH_TOOL in names and MCP_RUN_TOOL in names
    stable = [
        _IDENTITY,
        editing,
        _CODE_MODE if CODE_SCRIPT_TOOL in names else "",
        _SHELL_AND_VERIFICATION,
        _MCP_TOOLS if has_mcp else "",
        _CLARIFYING_QUESTIONS if ASK_USER_QUESTION_TOOL in names else "",
        advisor_section,
        _OUTPUT_DISCIPLINE,
    ]
    context = [
        started_line(prompt_input.started_at, prompt_input.zone),
        _workspace_section(
            code_session,
            prompt_input.git_status,
            include_skills=CODE_SKILL_TOOL in names,
            remote_instructions=prompt_input.remote_instructions,
            remote_skill_index=prompt_input.remote_skill_index,
        ),
        prompt_input.delegating_teammate,
        prompt_input.instructions or "",
    ]
    return session_context.appended("\n\n".join(section for section in stable if section), context)
