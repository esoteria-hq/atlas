"""Terminal formatting helpers for `atlas code` (zero third-party TUI dependencies)."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TextIO, cast

type JsonObject = dict[str, Any]

_RESET = "\x1b[0m"
_BOLD = "\x1b[1m"
_DIM = "\x1b[2m"
_CYAN = "\x1b[36m"
_GREEN = "\x1b[32m"
_YELLOW = "\x1b[33m"
_RED = "\x1b[31m"
_MAGENTA = "\x1b[35m"

_FRIENDLY_MODEL_LABELS: dict[str, str] = {
    "claude-opus-5-5": "Claude Opus 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "anthropic/claude-opus-5.5": "Claude Opus 5.5",
    "anthropic/claude-sonnet-5.5": "Claude Sonnet 5.5",
    "gpt-6-luna": "GPT-6 Luna",
    "gpt-5.6-luna": "GPT-5.6 Luna",
    "gpt-5.4": "GPT-5.4",
    "gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "gemini-3.8-flash": "Gemini 3.8 Flash",
    "gemini-3.5-flash-lite": "Gemini 3.5 Flash Lite",
    "gemini-3.1-pro": "Gemini 3.1 Pro",
    "deepseek-flash": "DeepSeek Flash",
    "deepseek-v4-pro": "DeepSeek V4 Pro",
    "kimi-k3.1-pro": "Kimi K3.1 Pro",
    "kimi-k3.1-pro-highspeed": "Kimi K3.1 Pro Fast",
    "kimi-k3": "Kimi K3",
}


def _catalog_model_label(model_key: str, models_info: JsonObject | None) -> str | None:
    raw_models = models_info.get("models") if models_info else None
    if not isinstance(raw_models, list):
        return None
    for item in cast(list[object], raw_models):
        if not isinstance(item, dict):
            continue
        entry = cast(JsonObject, item)
        if str(entry.get("id") or "").strip().lower() == model_key:
            label = str(entry.get("label") or "").strip()
            if label:
                return label
    return None


def friendly_model_label(model_id: str, models_info: JsonObject | None = None) -> str:
    """Return a clean human-readable label for a known model id, else the id itself."""
    cleaned = model_id.strip()
    if not cleaned:
        return ""
    key = cleaned.lower()
    if catalog_label := _catalog_model_label(key, models_info):
        return catalog_label
    return _FRIENDLY_MODEL_LABELS.get(key, cleaned)


def format_writer_label(session: JsonObject, models_info: JsonObject | None = None) -> str:
    """Format the active writer model label for CLI banners and `/status`."""
    override = str(session.get("model_override") or "").strip()
    if override:
        return friendly_model_label(override, models_info)
    default_raw = str((models_info.get("default_label") if models_info else None) or "").strip()
    writer = friendly_model_label(default_raw, models_info) if default_raw else "default"
    source = str(models_info.get("default_source_label") or "").strip() if models_info else ""
    return f"{writer} ({source})" if source else writer


def format_reviewer_label(session: JsonObject, models_info: JsonObject | None = None) -> str:
    """Format the active Fusion reviewer label for CLI banners and `/status`."""
    advisor = str(session.get("advisor_model") or "").strip()
    if advisor.lower() == "auto":
        suggested = str(
            session.get("suggested_advisor_model")
            or (models_info.get("suggested_advisor_model") if models_info else None)
            or ""
        ).strip()
        friendly = friendly_model_label(suggested, models_info)
        return f"Auto Fusion ({friendly})" if friendly else "Auto Fusion"
    if advisor:
        return friendly_model_label(advisor, models_info)
    return "Off"


def should_use_color(stream: TextIO, *, no_color: bool = False) -> bool:
    """Return True when ANSI colors should be emitted to `stream`."""
    if no_color or os.environ.get("NO_COLOR"):
        return False
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


@dataclass(frozen=True)
class TerminalRenderer:
    """Formats Atlas Code session banners, tool steps, diffs, approvals, and advisor notes."""

    out: TextIO = sys.stdout
    color: bool = True

    def style(self, text: str, *codes: str) -> str:
        if not self.color or not codes:
            return text
        return f"{''.join(codes)}{text}{_RESET}"

    def write(self, text: str) -> None:
        self.out.write(text)
        self.out.flush()

    def line(self, text: str = "") -> None:
        self.out.write(f"{text}\n")
        self.out.flush()

    def banner(self, session: JsonObject, models_info: JsonObject | None = None) -> None:
        repo = str(session.get("repo") or session.get("workspace_root") or "")
        branch = str(session.get("branch") or "")
        mode = str(session.get("approval_mode") or "ask")
        writer_badge = format_writer_label(session, models_info)
        reviewer = format_reviewer_label(session, models_info)
        device = str(session.get("device_name") or "This computer")
        harness = str(session.get("harness") or "atlas")
        sid = str(session.get("session_id") or "")[:10]

        header = self.style("atlas code", _BOLD, _CYAN)
        loc = f"{repo} ({branch})" if branch else repo
        self.line(f"{header}  {self.style(loc, _BOLD)}  {self.style(f'[{sid}]', _DIM)}")
        harness_part = f"  ·  Harness: {self.style(harness, _CYAN)}" if harness != "atlas" else ""
        meta = (
            f"  Writer: {self.style(writer_badge, _GREEN)}"
            f"  ·  Reviewer: {self.style(reviewer, _MAGENTA)}"
            f"{harness_part}"
            f"  ·  Machine: {self.style(device, _CYAN)}"
            f"  ·  Mode: {self.style(mode, _YELLOW)}"
        )
        self.line(meta)
        self.line(
            self.style(
                "  Commands: /model  /reviewer  /harness  /effort  /mode  /device  "
                "/diff  /pr  /ship  /status  /help  /quit",
                _DIM,
            )
        )
        self.line()

    def thought(self, text: str) -> None:
        cleaned = text.strip()
        if cleaned:
            self.line(self.style(f"  … {cleaned}", _DIM))

    def tool_start(self, payload: JsonObject) -> None:
        name = str(payload.get("name") or "tool")
        doing = str(payload.get("doing") or "")
        args = payload.get("arguments")
        hint = _compact_arg_hint(name, cast(JsonObject, args) if isinstance(args, dict) else {})
        label = hint or doing
        suffix = f" {self.style(label, _DIM)}" if label else ""
        self.line(f"  {self.style('▸', _CYAN)} {self.style(name, _BOLD)}{suffix}")

    def tool_output_delta(self, payload: JsonObject) -> None:
        chunk = str(payload.get("chunk") or "")
        if not chunk:
            return
        stream = str(payload.get("stream") or "stdout")
        for piece in chunk.splitlines():
            styled = self.style(piece, _RED if stream == "stderr" else _DIM)
            self.line(f"    │ {styled}")

    def tool_complete(self, payload: JsonObject) -> None:
        name = str(payload.get("name") or "tool")
        ok = bool(payload.get("ok", True))
        summary = str(payload.get("summary") or "")
        detail = payload.get("detail")
        mark = self.style("✓", _GREEN) if ok else self.style("✗", _RED)
        if isinstance(detail, dict):
            detail_obj = cast(JsonObject, detail)
            detail_kind = detail_obj.get("kind")
            if detail_kind == "advisor":
                self._render_advisor_detail(detail_obj, summary)
                return
            if detail_kind in ("edit", "write"):
                self._render_edit_detail(mark, name, detail_obj, summary)
                return
            if detail_kind == "shell":
                self._render_shell_detail(mark, name, detail_obj, summary)
                return
            if detail_kind == "search":
                self._render_search_detail(mark, name, detail_obj, summary)
                return
            if detail_kind == "task":
                self._render_subagent_detail(mark, name, detail_obj, summary)
                return
        if name in _SUBAGENT_TOOL_NAMES:
            self._render_subagent_detail(mark, name, {}, summary)
            return
        self.line(f"  {mark} {self.style(name, _BOLD)} {self.style(summary, _DIM)}")

    def _render_shell_detail(self, mark: str, name: str, detail: JsonObject, summary: str) -> None:
        code = detail.get("exit_code")
        code_part = f" (exit {code})" if isinstance(code, int) else ""
        self.line(f"  {mark} {self.style(name, _BOLD)} {self.style(summary + code_part, _DIM)}")

    def _render_search_detail(self, mark: str, name: str, detail: JsonObject, summary: str) -> None:
        count = detail.get("match_count")
        count_part = ""
        if isinstance(count, int) and not isinstance(count, bool):
            unit = "symbol" if name == "CodeSymbols" else "match"
            plural = "" if count == 1 else ("s" if unit == "symbol" else "es")
            count_part = f"{count} {unit}{plural}"
        if summary and count_part and count_part not in summary and f"({count}" not in summary:
            text = f"{summary} ({count_part})"
        else:
            text = summary or count_part
        self.line(f"  {mark} {self.style(name, _BOLD)} {self.style(text, _DIM)}")

    def _render_subagent_detail(
        self, mark: str, name: str, detail: JsonObject, summary: str
    ) -> None:
        title = str(detail.get("description") or summary or "").strip()
        tags = _subagent_tags(detail)
        tag_part = f" {self.style(tags, _CYAN)}" if tags else ""
        label = self.style(name, _BOLD, _MAGENTA)
        body = f" {self.style(title, _DIM)}" if title else ""
        self.line(f"  {mark} {label}{body}{tag_part}")
        wt_summary = str(detail.get("worktree_summary") or "").strip()
        for line in wt_summary.splitlines()[:2]:
            self.line(f"    {self.style('│', _DIM)} {self.style(line, _DIM)}")

    def _render_advisor_detail(self, detail: JsonObject, summary: str) -> None:
        raw_model = str(detail.get("model") or "").strip()
        model = friendly_model_label(raw_model) if raw_model else "CodeAdvisor"
        effort = str(detail.get("effort") or "")
        phase = str(detail.get("phase") or "")
        tags = " · ".join(part for part in (model, phase, effort) if part)
        advice = str(detail.get("advice") or summary or "").strip()
        heading = self.style("✦ CodeAdvisor", _BOLD, _MAGENTA)
        self.line(f"  {heading} {self.style(f'({tags})', _DIM)}")
        for line in advice.splitlines()[:12]:
            self.line(f"    {self.style('│', _MAGENTA)} {line}")

    def _render_edit_detail(self, mark: str, name: str, detail: JsonObject, summary: str) -> None:
        path = str(detail.get("path") or summary)
        added = int(detail.get("added") or 0)
        removed = int(detail.get("removed") or 0)
        counts = f"{self.style(f'+{added}', _GREEN)} {self.style(f'-{removed}', _RED)}"
        self.line(f"  {mark} {self.style(name, _BOLD)} {path}  {counts}")
        diff = str(detail.get("diff") or "").strip()
        if diff:
            self.diff(diff, max_lines=24, indent="    ")

    def diff(self, diff_text: str, *, max_lines: int = 200, indent: str = "") -> None:
        if not diff_text.strip():
            self.line(self.style(f"{indent}(no changes)", _DIM))
            return
        lines = diff_text.splitlines()
        shown = lines[:max_lines]
        for raw in shown:
            if raw.startswith("+") and not raw.startswith("+++"):
                self.line(f"{indent}{self.style(raw, _GREEN)}")
            elif raw.startswith("-") and not raw.startswith("---"):
                self.line(f"{indent}{self.style(raw, _RED)}")
            elif raw.startswith("@@"):
                self.line(f"{indent}{self.style(raw, _CYAN)}")
            elif raw.startswith(("diff ", "index ", "--- ", "+++ ")):
                self.line(f"{indent}{self.style(raw, _DIM)}")
            else:
                self.line(f"{indent}{raw}")
        if len(lines) > max_lines:
            omitted = len(lines) - max_lines
            self.line(self.style(f"{indent}… ({omitted} more lines; run /diff to inspect)", _DIM))

    def approval_card(self, card: JsonObject) -> None:
        title = str(card.get("title") or card.get("summary") or "Action needs approval")
        detail = _approval_preview(card)
        self.line()
        prefix = self.style("▲ Approval required:", _BOLD, _YELLOW)
        self.line(f"  {prefix} {self.style(title, _BOLD)}")
        if detail:
            self.line(f"    {self.style(detail, _DIM)}")

    def run_complete(self, payload: JsonObject) -> None:
        status = str(payload.get("status") or "complete")
        error = payload.get("error")
        if status == "error" and error:
            self.line(f"\n{self.style('Error:', _BOLD, _RED)} {error}")
        elif status == "yielded" and error:
            self.line(f"\n{self.style('Waiting:', _BOLD, _YELLOW)} {error}")
        elif status == "interrupted":
            self.line(self.style("\n(interrupted)", _YELLOW))
        usage = payload.get("usage")
        if isinstance(usage, dict):
            u = cast(JsonObject, usage)
            in_tok = int(u.get("input_tokens") or 0) + int(u.get("cached_tokens") or 0)
            out_tok = int(u.get("output_tokens") or 0)
            cost = float(u.get("cost_usd") or 0.0)
            cost_str = f" · ${cost:.4f}" if cost > 0 else ""
            if in_tok or out_tok:
                self.line(
                    self.style(
                        f"  [{status} · {in_tok:,} in / {out_tok:,} out{cost_str}]",
                        _DIM,
                    )
                )


_SUBAGENT_TOOL_NAMES = frozenset(
    {"Delegate", "Task", "CheckSubagent", "MessageSubagent", "StopSubagent"}
)


def _truncate(text: str, limit: int) -> str:
    cleaned = text.strip().splitlines()[0] if text.strip() else ""
    return cleaned[:limit] + ("…" if len(cleaned) > limit else "")


def _subagent_tags(detail: JsonObject) -> str:
    parts: list[str] = []
    sub_type = str(detail.get("subagent_type") or "").strip()
    if sub_type:
        parts.append(sub_type)
    sub_id = str(detail.get("subagent_id") or "").strip()
    if sub_id:
        parts.append(f"id={sub_id[:12]}")
    branch = str(detail.get("worktree_branch") or "").strip()
    if branch:
        parts.append(f"branch={branch}")
    elif detail.get("worktree_path"):
        parts.append("worktree")
    return f"[{' · '.join(parts)}]" if parts else ""


def _hint_path(args: JsonObject) -> str:
    return str(args["path"]) if isinstance(args.get("path"), str) else ""


def _hint_shell(args: JsonObject) -> str:
    return _truncate(str(args["command"]), 90) if isinstance(args.get("command"), str) else ""


def _hint_pattern(args: JsonObject) -> str:
    return str(args.get("pattern") or "")[:80]


def _hint_advisor(args: JsonObject) -> str:
    return f"phase={args['phase']}" if isinstance(args.get("phase"), str) else ""


def _hint_symbols(args: JsonObject) -> str:
    action = str(args.get("action") or "").strip()
    path = str(args.get("path") or "").strip()
    query = str(args.get("query") or "").strip()
    kind = str(args.get("kind") or "").strip()
    parts: list[str] = []
    if action:
        parts.append(action)
    if query:
        parts.append(f"{query} ({kind})" if kind else query)
    if path:
        parts.append(f"in {path}" if query else path)
    return _truncate(" ".join(parts), 90)


def _hint_delegate(args: JsonObject) -> str:
    sub_type = str(args.get("subagent_type") or args.get("type") or "").strip()
    label = _truncate(
        str(args.get("description") or args.get("title") or args.get("prompt") or ""), 70
    )
    parts: list[str] = []
    if sub_type:
        parts.append(f"[{sub_type}]")
    if label:
        parts.append(label)
    if args.get("isolated_worktree"):
        parts.append("[worktree]")
    resume = str(args.get("resume") or "").strip()
    if resume:
        parts.append(f"(resume {resume[:12]})")
    return " ".join(parts)


def _hint_check_subagent(args: JsonObject) -> str:
    sub_id = str(args.get("subagent_id") or "").strip()
    return f"id={sub_id}" if sub_id else "all subagents"


def _hint_message_subagent(args: JsonObject) -> str:
    sub_id = str(args.get("subagent_id") or "").strip()
    msg = _truncate(str(args.get("message") or ""), 60)
    if sub_id and msg:
        return f"-> {sub_id}: {msg}"
    if sub_id:
        return f"-> {sub_id}"
    return msg


def _hint_stop_subagent(args: JsonObject) -> str:
    if args.get("all"):
        return "all subagents"
    sub_id = str(args.get("subagent_id") or "").strip()
    return f"id={sub_id}" if sub_id else ""


_ARG_HINT_BUILDERS: dict[str, Callable[[JsonObject], str]] = {
    "CodeRead": _hint_path,
    "CodeEdit": _hint_path,
    "CodeWrite": _hint_path,
    "CodeShell": _hint_shell,
    "CodeGlob": _hint_pattern,
    "CodeGrep": _hint_pattern,
    "CodeAdvisor": _hint_advisor,
    "CodeSymbols": _hint_symbols,
    "Delegate": _hint_delegate,
    "Task": _hint_delegate,
    "CheckSubagent": _hint_check_subagent,
    "MessageSubagent": _hint_message_subagent,
    "StopSubagent": _hint_stop_subagent,
}


def _compact_arg_hint(name: str, args: JsonObject) -> str:
    builder = _ARG_HINT_BUILDERS.get(name)
    return builder(args) if builder is not None else ""


def _approval_preview(card: JsonObject) -> str:
    body = card.get("body")
    if isinstance(body, dict):
        b = cast(JsonObject, body)
        for key in ("command", "path", "summary", "description"):
            val = b.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()[:160]
    summary = card.get("summary")
    return str(summary).strip()[:160] if isinstance(summary, str) else ""
