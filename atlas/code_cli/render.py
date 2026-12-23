"""Terminal formatting helpers for `atlas code` (zero third-party TUI dependencies)."""

from __future__ import annotations

import os
import sys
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
        writer = str(
            session.get("model_override")
            or (models_info.get("default_label") if models_info else None)
            or "default"
        )
        source = (
            str(models_info.get("default_source_label") or "")
            if models_info and not session.get("model_override")
            else ""
        )
        writer_badge = f"{writer} ({source})" if source else writer
        advisor = session.get("advisor_model")
        suggested = str(session.get("suggested_advisor_model") or "")
        if advisor == "auto":
            reviewer = f"Auto Fusion ({suggested})" if suggested else "Auto Fusion"
        elif advisor:
            reviewer = str(advisor)
        else:
            reviewer = "Off"
        device = str(session.get("device_name") or "This computer")
        sid = str(session.get("session_id") or "")[:10]

        header = self.style("atlas code", _BOLD, _CYAN)
        loc = f"{repo} ({branch})" if branch else repo
        self.line(f"{header}  {self.style(loc, _BOLD)}  {self.style(f'[{sid}]', _DIM)}")
        meta = (
            f"  Writer: {self.style(writer_badge, _GREEN)}"
            f"  ·  Reviewer: {self.style(reviewer, _MAGENTA)}"
            f"  ·  Machine: {self.style(device, _CYAN)}"
            f"  ·  Mode: {self.style(mode, _YELLOW)}"
        )
        self.line(meta)
        self.line(
            self.style(
                "  Commands: /model  /reviewer  /effort  /mode  /device  /diff  /status  "
                "/checkpoints  /help  /quit",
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
                code = detail_obj.get("exit_code")
                code_part = f" (exit {code})" if isinstance(code, int) else ""
                self.line(
                    f"  {mark} {self.style(name, _BOLD)} {self.style(summary + code_part, _DIM)}"
                )
                return
        self.line(f"  {mark} {self.style(name, _BOLD)} {self.style(summary, _DIM)}")

    def _render_advisor_detail(self, detail: JsonObject, summary: str) -> None:
        model = str(detail.get("model") or "CodeAdvisor")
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


def _compact_arg_hint(name: str, args: JsonObject) -> str:
    if name in ("CodeRead", "CodeEdit", "CodeWrite") and isinstance(args.get("path"), str):
        return str(args["path"])
    if name == "CodeShell" and isinstance(args.get("command"), str):
        cmd = str(args["command"]).strip().splitlines()[0]
        return cmd[:90] + ("…" if len(cmd) > 90 else "")
    if name in ("CodeGlob", "CodeGrep"):
        pat = str(args.get("pattern") or "")
        return pat[:80]
    if name == "CodeAdvisor" and isinstance(args.get("phase"), str):
        return f"phase={args['phase']}"
    return ""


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
