"""`CodeSymbols`: workspace-bounded AST and symbol intelligence for Atlas Code.

Provides three read-only operations inside the bound workspace:
- `outline`: list top-level and nested symbols in one file with accurate line ranges and signatures.
- `find`: locate symbol definitions across the workspace ranked by match quality.
- `references`: locate whole-word symbol references across the workspace, marking definitions.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import fnmatch
import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas import paths
from atlas.tools.arguments import count, text
from atlas.tools.code_local_exec import (
    WorkspaceBoundaryError,
    resolve_workspace_path,
    resolve_workspace_root,
)
from atlas.tools.code_tools import session_or_error
from atlas.tools.declarations import ONLY_READS, JsonObject, Step, Words, register
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model
from atlas.tools.untrusted import FROM_OTHERS

type SymbolAction = Literal["outline", "find", "references"]
type SymbolKind = Literal[
    "class", "function", "method", "interface", "type", "enum", "const", "struct", "trait", "impl"
]

_VALID_ACTIONS: frozenset[str] = frozenset({"outline", "find", "references"})
_VALID_KINDS: frozenset[str] = frozenset(
    {"class", "function", "method", "interface", "type", "enum", "const", "struct", "trait", "impl"}
)
_DEFAULT_MAX_RESULTS = 100
_MAX_RESULTS = 250
_MAX_OUTLINE_BYTES = 2 * 1024 * 1024
_MAX_SCAN_BYTES = 512 * 1024
_MAX_SIGNATURE_CHARS = 160
_MAX_SNIPPET_CHARS = 240
_MAX_SCAN_FILES = 10_000
_SKIP_DIRS: frozenset[str] = frozenset(
    {
        *(".git", ".atlas-code", "node_modules", ".venv", "venv", "__pycache__"),
        *("dist", "out", ".next", "build", "target", ".verify"),
    }
)
_EXT_LANGUAGE: dict[str, str] = {
    ext: lang
    for lang, exts in (
        ("python", (".py", ".pyi")),
        ("typescript", (".ts", ".tsx", ".mts", ".cts")),
        ("javascript", (".js", ".jsx", ".mjs", ".cjs")),
        ("go", (".go",)),
        ("rust", (".rs",)),
        ("swift", (".swift",)),
        ("java", (".java",)),
        ("c", (".c", ".h")),
        ("cpp", (".cpp", ".cc", ".cxx", ".hpp", ".hh")),
    )
    for ext in exts
}
_NON_SYMBOL_KEYWORDS: frozenset[str] = frozenset(
    {
        *("if", "else", "for", "while", "do", "switch", "case", "catch", "try", "finally"),
        *("return", "throw", "new", "delete", "typeof", "await", "yield", "sizeof", "super"),
    }
)


class CodeSymbolsToolParams(BaseModel):
    """Parameters for the `CodeSymbols` read-only workspace symbol tool."""

    action: SymbolAction = Field(
        description="Operation: `outline` (file symbols), `find` (definitions), or `references`."
    )
    path: str | None = Field(
        default=None,
        description="Workspace-relative file path (`outline`), or optional subdir/glob filter.",
    )
    query: str | None = Field(
        default=None,
        description="Symbol name or query string (required for `find` and `references`).",
    )
    kind: SymbolKind | None = Field(
        default=None,
        description="Optional symbol kind filter (class, function, method, interface, type, etc.).",
    )
    max_results: int | None = Field(
        default=None,
        ge=1,
        le=_MAX_RESULTS,
        description=f"Maximum results (default {_DEFAULT_MAX_RESULTS}, at most {_MAX_RESULTS}).",
    )


@dataclass(frozen=True)
class SymbolInfo:
    """One extracted symbol definition with bounded signature and 1-indexed line range."""

    name: str
    kind: SymbolKind
    path: str
    line: int
    end_line: int
    signature: str
    parent: str | None = None

    def to_dict(self, *, include_path: bool = False) -> JsonObject:
        item: JsonObject = {"name": self.name, "kind": self.kind}
        if include_path:
            item["path"] = self.path
        item.update({"line": self.line, "end_line": self.end_line, "signature": self.signature})
        return {**item, "parent": self.parent} if self.parent else item


type _RuleFlag = Literal["", "container", "in_container", "nested_method"]


@dataclass(frozen=True)
class _LangRule:
    pattern: re.Pattern[str]
    kind: SymbolKind
    flag: _RuleFlag = ""


def _rules(*specs: tuple[str, SymbolKind, _RuleFlag]) -> tuple[_LangRule, ...]:
    return tuple(_LangRule(re.compile(expr), kind, flag) for expr, kind, flag in specs)


_ID = r"(?P<name>[A-Za-z_]\w*)"
_JID = r"(?P<name>[A-Za-z_$][\w$]*)"
_TS_EXP = r"^\s*(?:export\s+(?:default\s+)?)?(?:declare\s+)?"
_RS_VIS = r"^\s*(?:pub(?:\([^)]*\))?\s+)?"
_SW_VIS = r"^\s*(?:(?:public|private|fileprivate|internal|open|final|indirect)\s+)*"
_JV_VIS = r"^\s*(?:(?:public|private|protected|static|final|abstract|sealed|non-sealed)\s+)*"
_TS_ARROW = (
    r"^\s*export\s+(?:const|let|var)\s+"
    + _JID
    + r"\s*(?::[^=]+)?=\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=>"
)
_TS_METH = (
    r"^\s*(?:(?:public|private|protected|static|readonly|override|abstract|async|get|set)\s+)*"
    + _JID
    + r"\s*(?:<[^>]*>)?\s*\([^)]*\)\s*(?::[^{;]+)?\{"
)
_RS_FN = (
    _RS_VIS
    + r'(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?(?:extern\s+"[^"]+"\s+)?fn\s+'
    + _ID
    + r"\s*(?:<[^>]*>)?\s*\("
)
_JV_METH = (
    r"^\s*(?:(?:public|private|protected|static|final|abstract|synchronized|native|default)\s+)+"
    r"(?:<[^>]+>\s+)?[\w<>\[\], ?]+\s+" + _ID + r"\s*\("
)
_CPP_FN = (
    r"^\s*(?:(?:static|inline|extern|virtual|constexpr|const|unsigned|signed|struct|typename|"
    r"auto)\s+)*[A-Za-z_][\w:<>*&\s]*?\b(?P<name>[A-Za-z_]\w*(?:::[A-Za-z_~]\w*)?)"
    r"\s*\([^;]*\)\s*(?:const\s*)?(?:override\s*)?(?:noexcept\s*)?\{"
)

_TS_JS_RULES = _rules(
    (_TS_EXP + r"(?:abstract\s+)?class\s+" + _JID, "class", "container"),
    (_TS_EXP + r"interface\s+" + _JID, "interface", "container"),
    (_TS_EXP + r"type\s+" + _JID + r"\s*(?:<[^>]*>)?\s*=", "type", ""),
    (_TS_EXP + r"(?:const\s+)?enum\s+" + _JID, "enum", "container"),
    (_TS_EXP + r"(?:async\s+)?function\s*\*?\s*" + _JID + r"\s*(?:<[^>]*>)?\s*\(", "function", ""),
    (_TS_ARROW, "function", ""),
    (r"^\s*export\s+(?:const|let|var)\s+" + _JID + r"\b", "const", ""),
    (_TS_METH, "method", "in_container"),
)
_C_CPP_RULES = _rules(
    (
        r"^\s*(?:template\s*<[^>]*>\s*)?class\s+(?:[A-Z_]+\s+)?" + _ID + r"\s*(?:[:{]|final)",
        "class",
        "container",
    ),
    (r"^\s*(?:typedef\s+)?struct\s+" + _ID + r"\s*[:{]", "struct", "container"),
    (r"^\s*(?:typedef\s+)?enum\s+(?:class\s+|struct\s+)?" + _ID + r"\s*[:{]", "enum", "container"),
    (r"^\s*using\s+" + _ID + r"\s*=", "type", ""),
    (_CPP_FN, "function", "nested_method"),
)
_LANG_RULES: dict[str, tuple[_LangRule, ...]] = {
    "typescript": _TS_JS_RULES,
    "javascript": _TS_JS_RULES,
    "go": _rules(
        (r"^\s*func\s*\([^)]+\)\s*" + _ID + r"\s*(?:\[[^\]]*\])?\s*\(", "method", ""),
        (r"^\s*func\s+" + _ID + r"\s*(?:\[[^\]]*\])?\s*\(", "function", ""),
        (r"^\s*type\s+" + _ID + r"\s*(?:\[[^\]]*\])?\s*struct\b", "struct", "container"),
        (r"^\s*type\s+" + _ID + r"\s*(?:\[[^\]]*\])?\s*interface\b", "interface", "container"),
        (r"^\s*type\s+" + _ID + r"\b", "type", ""),
        (r"^\s*const\s+" + _ID + r"\b", "const", ""),
    ),
    "rust": _rules(
        (_RS_VIS + r"struct\s+" + _ID, "struct", "container"),
        (_RS_VIS + r"enum\s+" + _ID, "enum", "container"),
        (_RS_VIS + r"(?:unsafe\s+)?trait\s+" + _ID, "trait", "container"),
        (
            r"^\s*(?:unsafe\s+)?impl(?:<[^>]*>)?\s+(?:[A-Za-z_][\w:<>]*\s+for\s+)?(?P<name>[A-Za-z_][\w:]*)",
            "impl",
            "container",
        ),
        (_RS_FN, "function", "nested_method"),
        (_RS_VIS + r"type\s+" + _ID + r"\b", "type", ""),
        (_RS_VIS + r"const\s+(?P<name>[A-Z_][A-Z0-9_]*)\s*:", "const", ""),
    ),
    "swift": _rules(
        (_SW_VIS + r"(?:class|actor)\s+" + _ID, "class", "container"),
        (_SW_VIS + r"struct\s+" + _ID, "struct", "container"),
        (_SW_VIS + r"enum\s+" + _ID, "enum", "container"),
        (_SW_VIS + r"protocol\s+" + _ID, "interface", "container"),
        (_SW_VIS + r"extension\s+(?P<name>[A-Za-z_][\w.]*)", "impl", "container"),
        (_SW_VIS + r"typealias\s+" + _ID, "type", ""),
        (
            _SW_VIS + r"(?:(?:static|class|override|mutating|nonmutating)\s+)*func\s+" + _ID,
            "function",
            "nested_method",
        ),
    ),
    "java": _rules(
        (_JV_VIS + r"(?:class|record)\s+" + _ID, "class", "container"),
        (_JV_VIS + r"interface\s+" + _ID, "interface", "container"),
        (_JV_VIS + r"enum\s+" + _ID, "enum", "container"),
        (_JV_METH, "method", "in_container"),
    ),
    "c": _C_CPP_RULES,
    "cpp": _C_CPP_RULES,
}


def _bound_text(raw: str, limit: int) -> str:
    collapsed = " ".join(raw.strip().split())
    return collapsed if len(collapsed) <= limit else collapsed[: limit - 1].rstrip() + "…"


def _language_for(path: str) -> str | None:
    return _EXT_LANGUAGE.get(PurePosixPath(path).suffix.lower())


def _read_source(path: Path, *, max_bytes: int) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _python_func_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    ret = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return _bound_text(f"{prefix} {node.name}({ast.unparse(node.args)}){ret}", _MAX_SIGNATURE_CHARS)


def _python_class_signature(node: ast.ClassDef) -> str:
    bases = ", ".join(ast.unparse(base) for base in node.bases)
    header = f"class {node.name}({bases})" if bases else f"class {node.name}"
    return _bound_text(header, _MAX_SIGNATURE_CHARS)


def _python_const_symbol(
    stmt: ast.Assign | ast.AnnAssign, lines: list[str], rel_path: str
) -> SymbolInfo | None:
    target = stmt.targets[0] if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 else None
    if isinstance(stmt, ast.AnnAssign):
        target = stmt.target
    if not isinstance(target, ast.Name) or not target.id.isupper() or len(target.id) < 2:
        return None
    line_no = stmt.lineno
    raw_line = lines[line_no - 1] if 0 < line_no <= len(lines) else target.id
    return SymbolInfo(
        target.id,
        "const",
        rel_path,
        line_no,
        stmt.end_lineno or line_no,
        _bound_text(raw_line, _MAX_SIGNATURE_CHARS),
    )


def _walk_python_body(
    body: list[ast.stmt],
    lines: list[str],
    rel_path: str,
    *,
    parent: str | None = None,
    in_class: bool = False,
) -> list[SymbolInfo]:
    symbols: list[SymbolInfo] = []
    for stmt in body:
        if isinstance(stmt, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            is_cls = isinstance(stmt, ast.ClassDef)
            kind: SymbolKind = "class" if is_cls else ("method" if in_class else "function")
            sig = _python_class_signature(stmt) if is_cls else _python_func_signature(stmt)
            end = stmt.end_lineno or stmt.lineno
            symbols.append(SymbolInfo(stmt.name, kind, rel_path, stmt.lineno, end, sig, parent))
            qualified = f"{parent}.{stmt.name}" if parent else stmt.name
            symbols.extend(
                _walk_python_body(stmt.body, lines, rel_path, parent=qualified, in_class=is_cls)
            )
        elif parent is None and isinstance(stmt, ast.TypeAlias):
            sig = _bound_text(ast.unparse(stmt), _MAX_SIGNATURE_CHARS)
            end = stmt.end_lineno or stmt.lineno
            symbols.append(SymbolInfo(stmt.name.id, "type", rel_path, stmt.lineno, end, sig))
        elif parent is None and isinstance(stmt, ast.Assign | ast.AnnAssign):
            if (const := _python_const_symbol(stmt, lines, rel_path)) is not None:
                symbols.append(const)
    return symbols


def _strip_comments_and_strings(line: str, *, in_block: bool) -> tuple[str, bool]:
    out: list[str] = []
    idx, length, quote = 0, len(line), None
    while idx < length:
        ch, nxt = line[idx], line[idx + 1] if idx + 1 < length else ""
        if in_block:
            if ch == "*" and nxt == "/":
                in_block, idx = False, idx + 2
            else:
                idx += 1
            continue
        if quote is not None:
            if ch == "\\" and idx + 1 < length:
                idx += 2
                continue
            if ch == quote:
                quote = None
            idx += 1
            continue
        if ch == "/" and nxt == "/":
            break
        if ch == "/" and nxt == "*":
            in_block, idx = True, idx + 2
            continue
        if ch in ('"', "'", "`"):
            quote, idx = ch, idx + 1
            continue
        out.append(ch)
        idx += 1
    return "".join(out), in_block


def _find_brace_end(cleaned_lines: list[str], start_idx: int) -> int:
    depth, opened = 0, False
    max_header_idx = min(len(cleaned_lines), start_idx + 4)
    for idx in range(start_idx, len(cleaned_lines)):
        for ch in cleaned_lines[idx]:
            if ch == "{":
                depth, opened = depth + 1, True
            elif ch == "}" and opened:
                depth -= 1
                if depth == 0:
                    return idx + 1
            elif ch == ";" and not opened:
                return idx + 1
        if not opened and idx + 1 >= max_header_idx:
            return start_idx + 1
    return start_idx + 1


def _match_rule(
    line: str, rules: tuple[_LangRule, ...], *, in_container: bool
) -> tuple[_LangRule, str] | None:
    for rule in rules:
        if rule.flag == "in_container" and not in_container:
            continue
        matched = rule.pattern.match(line)
        if matched is not None and matched.group("name") not in _NON_SYMBOL_KEYWORDS:
            return rule, matched.group("name")
    return None


def _extract_brace_symbols(source: str, rel_path: str, language: str) -> list[SymbolInfo]:
    rules = _LANG_RULES.get(language)
    if not rules:
        return []
    lines = source.splitlines()
    cleaned: list[str] = []
    in_block = False
    for line in lines:
        stripped, in_block = _strip_comments_and_strings(line, in_block=in_block)
        cleaned.append(stripped)
    symbols: list[SymbolInfo] = []
    containers: list[tuple[str, int]] = []
    for idx, clean_line in enumerate(cleaned):
        line_no = idx + 1
        while containers and line_no > containers[-1][1]:
            containers.pop()
        if not clean_line.strip():
            continue
        hit = _match_rule(clean_line, rules, in_container=bool(containers))
        if hit is None:
            continue
        rule, name = hit
        end_line = _find_brace_end(cleaned, idx)
        parent = containers[-1][0] if containers else None
        kind: SymbolKind = "method" if (rule.flag == "nested_method" and parent) else rule.kind
        signature = _bound_text(lines[idx].rstrip("{").strip(), _MAX_SIGNATURE_CHARS)
        symbols.append(
            SymbolInfo(name, kind, rel_path, line_no, end_line, signature, parent=parent)
        )
        if rule.flag == "container" and end_line > line_no:
            containers.append((name, end_line))
    return symbols


def extract_file_symbols(
    source: str, rel_path: str, *, strict_syntax: bool = False
) -> list[SymbolInfo]:
    """Extract symbols from `source` for `rel_path` using Python `ast` or multi-language rules."""
    language = _language_for(rel_path)
    if language is None:
        return []
    if language == "python":
        try:
            return _walk_python_body(ast.parse(source).body, source.splitlines(), rel_path)
        except SyntaxError:
            if strict_syntax:
                raise
            return []
    return _extract_brace_symbols(source, rel_path, language)


def _glob_matches(rel_posix: str, pattern: str) -> bool:
    if fnmatch.fnmatch(rel_posix, pattern):
        return True
    if "/" not in pattern and fnmatch.fnmatch(PurePosixPath(rel_posix).name, pattern):
        return True
    if pattern.startswith("**/") and fnmatch.fnmatch(rel_posix, pattern[3:]):
        return True
    return PurePosixPath(rel_posix).match(pattern)


def _resolve_scope(root: Path, raw_path: str | None) -> tuple[Path, str | None]:
    if not raw_path:
        return root, None
    if any(ch in raw_path for ch in "*?["):
        if Path(raw_path).is_absolute() or ".." in PurePosixPath(raw_path).parts:
            raise WorkspaceBoundaryError(f"Glob pattern escapes workspace root: {raw_path}")
        return root, raw_path
    target, _ = resolve_workspace_path(root, raw_path, must_exist=True)
    return target, None


def _iter_source_files(root: Path, base: Path, glob_filter: str | None) -> list[tuple[Path, str]]:
    if base.is_file():
        rel = base.relative_to(root).as_posix()
        return [] if (glob_filter and not _glob_matches(rel, glob_filter)) else [(base, rel)]
    found: list[tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _SKIP_DIRS
            and (Path(dirpath) / d).resolve(strict=False).is_relative_to(root)
        )
        current = Path(dirpath)
        for filename in sorted(filenames):
            candidate = (current / filename).resolve(strict=False)
            if not candidate.is_relative_to(root) or not candidate.is_file():
                continue
            rel = candidate.relative_to(root).as_posix()
            if glob_filter and not _glob_matches(rel, glob_filter):
                continue
            found.append((candidate, rel))
            if len(found) >= _MAX_SCAN_FILES:
                return found
    return found


def _bounded_result(
    action: SymbolAction, key: str, items: list[JsonObject], total: int, cap: int, **extra: object
) -> JsonObject:
    return {"action": action, **extra, key: items, "total": total, "truncated": total > cap}


def outline_file(
    workspace: str | Path,
    path: str,
    *,
    kind: SymbolKind | None = None,
    max_results: int = _DEFAULT_MAX_RESULTS,
) -> JsonObject:
    """List top-level and nested symbols in a single workspace-bounded file."""
    root = resolve_workspace_root(workspace)
    target, rel = resolve_workspace_path(root, path, must_exist=True)
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {rel}")
    language = _language_for(rel)
    if language is None:
        raise ValueError(f"Unsupported language for symbol outline: {rel}")
    source = _read_source(target, max_bytes=_MAX_OUTLINE_BYTES)
    if source is None:
        raise ValueError(f"File is binary, unreadable, or exceeds the 2 MiB outline limit: {rel}")
    symbols = extract_file_symbols(source, rel, strict_syntax=True)
    if kind is not None:
        symbols = [sym for sym in symbols if sym.kind == kind]
    cap = max(1, min(max_results, _MAX_RESULTS))
    rows = [sym.to_dict() for sym in symbols[:cap]]
    return _bounded_result(
        "outline", "symbols", rows, len(symbols), cap, path=rel, language=language
    )


def _match_rank(symbol: SymbolInfo, query: str, q_lower: str) -> int | None:
    qualified = f"{symbol.parent}.{symbol.name}" if symbol.parent else symbol.name
    if symbol.name == query or qualified == query:
        return 0
    name_lower, qual_lower = symbol.name.lower(), qualified.lower()
    if name_lower == q_lower or qual_lower == q_lower:
        return 1
    if name_lower.startswith(q_lower) or qual_lower.startswith(q_lower):
        return 2
    return 3 if (q_lower in name_lower or q_lower in qual_lower) else None


def find_symbols(
    workspace: str | Path,
    query: str,
    *,
    path: str | None = None,
    kind: SymbolKind | None = None,
    max_results: int = _DEFAULT_MAX_RESULTS,
) -> JsonObject:
    """Find symbol definitions across the workspace ranked by exact, prefix, then substring."""
    root = resolve_workspace_root(workspace)
    target, glob_filter = _resolve_scope(root, path)
    q_lower = query.lower()
    scored: list[tuple[int, int, str, int, SymbolInfo]] = []
    for file_path, rel in _iter_source_files(root, target, glob_filter):
        if (
            _language_for(rel) is None
            or (source := _read_source(file_path, max_bytes=_MAX_SCAN_BYTES)) is None
        ):
            continue
        scored.extend(
            (rank, len(sym.name), sym.path, sym.line, sym)
            for sym in extract_file_symbols(source, rel)
            if (kind is None or sym.kind == kind)
            and (rank := _match_rank(sym, query, q_lower)) is not None
        )
    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3]))
    cap = max(1, min(max_results, _MAX_RESULTS))
    rows = [item[4].to_dict(include_path=True) for item in scored[:cap]]
    return _bounded_result("find", "symbols", rows, len(scored), cap, query=query)


def _parse_rg_ref_line(raw_line: str, root: Path) -> tuple[str, int, str] | None:
    if not raw_line:
        return None
    try:
        event = cast(JsonObject, json.loads(raw_line))
    except json.JSONDecodeError:
        return None
    if event.get("type") != "match":
        return None
    data = cast(JsonObject, event.get("data") or {})
    raw_path = str(cast(JsonObject, data.get("path") or {}).get("text") or "")
    resolved = (root / raw_path).resolve(strict=False) if raw_path else None
    if resolved is None or not resolved.is_relative_to(root):
        return None
    line_text = str(cast(JsonObject, data.get("lines") or {}).get("text") or "").rstrip("\r\n")
    return resolved.relative_to(root).as_posix(), int(data.get("line_number") or 0), line_text


async def _scan_refs_rg(
    rg_bin: str, root: Path, target: Path, query: str, glob_filter: str | None
) -> list[tuple[str, int, str]]:
    cmd = [rg_bin, "--json", "--no-heading", "--line-number", "--color=never"]
    for skip in sorted(_SKIP_DIRS):
        cmd.extend(["--glob", f"!{skip}/**"])
    if glob_filter:
        cmd.extend(["--glob", glob_filter])
    cmd.extend(["--", rf"\b{re.escape(query)}\b", str(target)])
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(root),
        env=paths.program_environment(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = await asyncio.wait_for(proc.communicate(), timeout=30)
    if proc.returncode not in (0, 1):
        raise ValueError(stderr_bytes.decode("utf-8", errors="replace").strip() or "ripgrep failed")
    lines = stdout_bytes.decode("utf-8", errors="replace").splitlines()
    return [hit for raw in lines if (hit := _parse_rg_ref_line(raw, root)) is not None]


def _scan_refs_python(
    root: Path, target: Path, query: str, glob_filter: str | None
) -> list[tuple[str, int, str]]:
    compiled = re.compile(rf"\b{re.escape(query)}\b")
    hits: list[tuple[str, int, str]] = []
    for file_path, rel in _iter_source_files(root, target, glob_filter):
        source = _read_source(file_path, max_bytes=_MAX_SCAN_BYTES)
        if source is None:
            continue
        for idx, line in enumerate(source.splitlines(), start=1):
            if compiled.search(line):
                hits.append((rel, idx, line))
    return hits


def _definition_lines(root: Path, rel: str, query: str) -> frozenset[int]:
    if _language_for(rel) is None:
        return frozenset()
    source = _read_source(root / rel, max_bytes=_MAX_SCAN_BYTES)
    if source is None:
        return frozenset()
    return frozenset(sym.line for sym in extract_file_symbols(source, rel) if sym.name == query)


async def find_references(
    workspace: str | Path,
    query: str,
    *,
    path: str | None = None,
    max_results: int = _DEFAULT_MAX_RESULTS,
) -> JsonObject:
    """Find whole-word symbol references across the workspace, marking definition lines."""
    root = resolve_workspace_root(workspace)
    target, glob_filter = _resolve_scope(root, path)
    rg_bin = shutil.which("rg")
    if rg_bin is not None:
        raw_hits = await _scan_refs_rg(rg_bin, root, target, query, glob_filter)
    else:
        raw_hits = await asyncio.to_thread(_scan_refs_python, root, target, query, glob_filter)
    raw_hits.sort(key=lambda item: (item[0], item[1]))
    cap = max(1, min(max_results, _MAX_RESULTS))
    def_cache: dict[str, frozenset[int]] = {}
    references: list[JsonObject] = []
    for rel, line_no, line_text in raw_hits[:cap]:
        if rel not in def_cache:
            def_cache[rel] = _definition_lines(root, rel, query)
        references.append(
            {
                "path": rel,
                "line": line_no,
                "text": _bound_text(line_text, _MAX_SNIPPET_CHARS),
                "is_definition": line_no in def_cache[rel],
            }
        )
    return _bounded_result("references", "references", references, len(raw_hits), cap, query=query)


@dataclass(frozen=True)
class _ValidatedRequest:
    workspace_root: str
    action: SymbolAction
    kind: SymbolKind | None
    max_results: int


def _validate_request(args: JsonObject, context: ToolContext) -> _ValidatedRequest | str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    if session.device_id is not None:
        return tool_error(
            "CodeSymbols is only supported on local workspaces; use CodeRead or CodeGrep on "
            "remote desktop sessions.",
            code="unsupported_remote",
        )
    raw_action = (text(args, "action") or "").strip().lower()
    if raw_action not in _VALID_ACTIONS:
        return tool_error(
            f"Unknown action {raw_action!r}; use 'outline', 'find', or 'references'.",
            category="invalid_arguments",
        )
    raw_kind = text(args, "kind")
    kind: SymbolKind | None = None
    if raw_kind is not None:
        normalized = raw_kind.strip().lower()
        if normalized not in _VALID_KINDS:
            valid = ", ".join(sorted(_VALID_KINDS))
            return tool_error(
                f"Unsupported symbol kind {raw_kind!r}; expected: {valid}.",
                category="invalid_arguments",
            )
        kind = cast(SymbolKind, normalized)
    cap = count(args, "max_results", _DEFAULT_MAX_RESULTS, at_most=_MAX_RESULTS)
    return _ValidatedRequest(session.workspace_root, cast(SymbolAction, raw_action), kind, cap)


async def _dispatch_symbols(req: _ValidatedRequest, args: JsonObject) -> JsonObject | str:
    if req.action == "outline":
        if (path := text(args, "path")) is None:
            return tool_error(
                "path is required when action is 'outline'.", category="invalid_arguments"
            )
        return await asyncio.to_thread(
            outline_file, req.workspace_root, path, kind=req.kind, max_results=req.max_results
        )
    if (query := text(args, "query")) is None:
        return tool_error(
            f"query is required when action is '{req.action}'.", category="invalid_arguments"
        )
    scope = text(args, "path")
    if req.action == "find":
        return await asyncio.to_thread(
            find_symbols,
            req.workspace_root,
            query,
            path=scope,
            kind=req.kind,
            max_results=req.max_results,
        )
    return await find_references(req.workspace_root, query, path=scope, max_results=req.max_results)


_HANDLED_ERRORS = (
    SyntaxError,
    WorkspaceBoundaryError,
    FileNotFoundError,
    IsADirectoryError,
    ValueError,
    OSError,
)


def _format_error(err: Exception) -> str:
    if isinstance(err, SyntaxError):
        return tool_error(f"Syntax error at line {err.lineno}: {err.msg}", code="syntax_error")
    if isinstance(err, WorkspaceBoundaryError):
        return tool_error(str(err), code="workspace_boundary")
    return tool_error(str(err))


async def code_symbols(args: JsonObject, context: ToolContext) -> str:
    """Execute a workspace-bounded `CodeSymbols` outline, definition lookup, or reference scan."""
    req = _validate_request(args, context)
    if isinstance(req, str):
        return req
    try:
        result = await _dispatch_symbols(req, args)
    except _HANDLED_ERRORS as err:
        return _format_error(err)
    if isinstance(result, str):
        return result
    with contextlib.suppress(TypeError):
        return json.dumps({**result, "untrusted": FROM_OTHERS}, ensure_ascii=False)
    return tool_error("Failed to serialize symbol results.")


def _symbols_step() -> Step:
    def about(args: JsonObject) -> Words | None:
        action = (text(args, "action") or "").strip().lower()
        if action == "outline":
            path = text(args, "path")
            return ("read", f"outline of {path}") if path else None
        query = text(args, "query")
        if action == "find" and query:
            return ("find", f"symbol {query}")
        if action == "references" and query:
            return ("find", f"references to {query}")
        return None

    return Step(("search", "workspace symbols"), about=about)


register(
    "CodeSymbols",
    schema_from_model(
        "Inspect workspace AST and symbol structure without reading entire files. Use "
        "`action='outline'` with `path` to list classes, functions, methods, interfaces, types, "
        "enums, and exported constants with line ranges and signatures; `action='find'` with "
        "`query` to locate symbol definitions ranked by match quality; or `action='references'` "
        "with `query` to find whole-word symbol references across the workspace. Prefer this over "
        "reading huge files or grepping blindly for definitions. Strictly read-only and bounded "
        "to the active workspace.",
        CodeSymbolsToolParams,
    ),
    code_symbols,
    namespace="atlas",
    step=_symbols_step(),
    status="coding",
    effects=ONLY_READS,
    needs=None,
    from_others=True,
)
