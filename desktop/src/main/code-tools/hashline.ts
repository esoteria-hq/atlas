// Deterministic FNV-1a 2-char hex line hashes, anchored/exact edits, and unified diffs for Atlas
// Code workspace tools.
import type { CodeHashlineEdit } from "../../contract/generated";

const FNV_OFFSET_BASIS = 0x811c9dc5;
const FNV_PRIME = 0x01000193;
const REF_PATTERN = /^(\d+):([0-9a-f]{2})$/i;
const CONTEXT_LINES = 3;
const MAX_LCS_CELLS = 1_000_000;

/** Computes the 2-char lowercase hex FNV-1a folded hash of a single line (trailing CR stripped). */
export function lineHash(line: string): string {
  const bytes = Buffer.from(line.replace(/\r$/, ""), "utf8");
  let hash = FNV_OFFSET_BASIS;
  for (const byte of bytes) {
    hash ^= byte;
    hash = Math.imul(hash, FNV_PRIME) >>> 0;
  }
  const folded = ((hash >>> 24) ^ (hash >>> 16) ^ (hash >>> 8) ^ hash) & 0xff;
  return folded.toString(16).padStart(2, "0");
}

/** Formats lines as `<line>:<2-char-hash>|<text>` starting at `startLine` (1-indexed). */
export function formatHashlines(lines: readonly string[], startLine = 1): string {
  if (lines.length === 0) return "";
  return lines
    .map((line, index) => {
      const clean = line.replace(/\r$/, "");
      return `${startLine + index}:${lineHash(clean)}|${clean}`;
    })
    .join("\n");
}

/** Splits file text into logical lines while preserving EOL style and trailing-newline presence. */
export function splitFileLines(text: string): {
  lines: string[];
  eol: "\n" | "\r\n";
  hasTrailingNewline: boolean;
} {
  const eol: "\n" | "\r\n" = text.includes("\r\n") ? "\r\n" : "\n";
  if (text.length === 0) {
    return { lines: [], eol, hasTrailingNewline: false };
  }
  const normalized = text.replace(/\r\n/g, "\n");
  const hasTrailingNewline = normalized.endsWith("\n");
  const body = hasTrailingNewline ? normalized.slice(0, -1) : normalized;
  return { lines: body.split("\n"), eol, hasTrailingNewline };
}

interface ParsedRef {
  line: number;
  hash: string;
}

interface ResolvedEdit {
  op: CodeHashlineEdit["op"];
  startLine: number;
  endLine: number;
  replacementLines: string[];
}

function parseRef(raw: string): ParsedRef {
  const match = REF_PATTERN.exec(raw.trim());
  if (!match) {
    throw new Error(`Invalid hashline reference "${raw}": expected "<line>:<2-char-hex>".`);
  }
  const line = Number(match[1]);
  const hash = (match[2] ?? "").toLowerCase();
  if (!Number.isInteger(line) || line < 1) {
    throw new Error(`Invalid line number in reference "${raw}": must be >= 1.`);
  }
  return { line, hash };
}

function contextSnippet(lines: readonly string[], centerLine: number): string {
  if (lines.length === 0) return "(file is empty)";
  const from = Math.max(1, centerLine - 2);
  const to = Math.min(lines.length, centerLine + 2);
  return formatHashlines(lines.slice(from - 1, to), from);
}

function verifyRef(lines: readonly string[], raw: string): number {
  const { line, hash } = parseRef(raw);
  if (line > lines.length) {
    throw new Error(
      `Line reference "${raw}" is out of range (file has ${lines.length} line(s)).\n` +
        `Actual lines near end:\n${contextSnippet(lines, lines.length)}`,
    );
  }
  const actualLine = lines[line - 1] ?? "";
  const actualHash = lineHash(actualLine);
  if (actualHash !== hash) {
    throw new Error(
      `Hash mismatch at line ${line}: expected ${line}:${hash}, found ${line}:${actualHash}.\n` +
        `Actual lines around line ${line}:\n${contextSnippet(lines, line)}`,
    );
  }
  return line;
}

/** Applies anchored hashline edits atomically (bottom-up) after strict verification and overlap
 * checks. */
export function applyHashlineEdits(original: string, edits: readonly CodeHashlineEdit[]): string {
  if (edits.length === 0) return original;
  const { lines, eol, hasTrailingNewline } = splitFileLines(original);
  const resolved: ResolvedEdit[] = edits.map((edit) => {
    const startLine = verifyRef(lines, edit.start_ref);
    const endLine =
      edit.end_ref !== undefined && edit.end_ref !== null && edit.end_ref !== ""
        ? verifyRef(lines, edit.end_ref)
        : startLine;
    if (endLine < startLine) {
      throw new Error(
        `Invalid edit range: end_ref line ${endLine} precedes start_ref line ${startLine}.`,
      );
    }
    const replacementLines = (edit.content ?? "").replace(/\r\n/g, "\n").split("\n");
    return {
      op: edit.op,
      startLine,
      endLine,
      replacementLines,
    };
  });

  const sortedAsc = [...resolved].sort(
    (left, right) => left.startLine - right.startLine || left.endLine - right.endLine,
  );
  for (let index = 1; index < sortedAsc.length; index += 1) {
    const prev = sortedAsc[index - 1];
    const curr = sortedAsc[index];
    if (prev && curr && prev.endLine >= curr.startLine) {
      throw new Error(
        `Overlapping edit ranges: lines ${prev.startLine}-${prev.endLine} overlap with lines ${curr.startLine}-${curr.endLine}.`,
      );
    }
  }

  const next = [...lines];
  // Apply bottom-up so earlier edits never shift the line numbers of remaining edits.
  const sortedDesc = [...sortedAsc].reverse();
  for (const edit of sortedDesc) {
    if (edit.op === "replace") {
      next.splice(edit.startLine - 1, edit.endLine - edit.startLine + 1, ...edit.replacementLines);
    } else if (edit.op === "delete") {
      next.splice(edit.startLine - 1, edit.endLine - edit.startLine + 1);
    } else {
      next.splice(edit.endLine, 0, ...edit.replacementLines);
    }
  }

  if (next.length === 0) return "";
  return next.join(eol) + (hasTrailingNewline ? eol : "");
}

/** Replaces an exact substring once (requiring uniqueness) or everywhere when `replaceAll` is
 * true. */
export function applyExactEdit(
  original: string,
  oldString: string,
  newString: string,
  replaceAll = false,
): string {
  if (oldString.length === 0) {
    throw new Error("old_string must not be empty.");
  }
  const first = original.indexOf(oldString);
  if (first === -1) {
    throw new Error("old_string was not found in the file.");
  }
  if (replaceAll) {
    return original.split(oldString).join(newString);
  }
  const second = original.indexOf(oldString, first + oldString.length);
  if (second !== -1) {
    let count = 2;
    let pos = original.indexOf(oldString, second + oldString.length);
    while (pos !== -1) {
      count += 1;
      pos = original.indexOf(oldString, pos + oldString.length);
    }
    throw new Error(
      `old_string matched ${count} times; provide more surrounding context or set replace_all: true.`,
    );
  }
  return original.slice(0, first) + newString + original.slice(first + oldString.length);
}

interface DiffOp {
  kind: "equal" | "delete" | "insert";
  line: string;
}

function diffLines(before: readonly string[], after: readonly string[]): DiffOp[] {
  let prefix = 0;
  const minLen = Math.min(before.length, after.length);
  while (prefix < minLen && before[prefix] === after[prefix]) {
    prefix += 1;
  }

  let suffix = 0;
  while (
    suffix < minLen - prefix &&
    before[before.length - 1 - suffix] === after[after.length - 1 - suffix]
  ) {
    suffix += 1;
  }

  const ops: DiffOp[] = [];
  for (let i = 0; i < prefix; i += 1) {
    ops.push({ kind: "equal", line: before[i] ?? "" });
  }

  const midBefore = before.slice(prefix, before.length - suffix);
  const midAfter = after.slice(prefix, after.length - suffix);

  if (midBefore.length === 0) {
    for (const line of midAfter) ops.push({ kind: "insert", line });
  } else if (midAfter.length === 0) {
    for (const line of midBefore) ops.push({ kind: "delete", line });
  } else if (midBefore.length * midAfter.length <= MAX_LCS_CELLS) {
    ops.push(...lcsDiff(midBefore, midAfter));
  } else {
    for (const line of midBefore) ops.push({ kind: "delete", line });
    for (const line of midAfter) ops.push({ kind: "insert", line });
  }

  for (let i = before.length - suffix; i < before.length; i += 1) {
    ops.push({ kind: "equal", line: before[i] ?? "" });
  }
  return ops;
}

function lcsDiff(before: readonly string[], after: readonly string[]): DiffOp[] {
  const m = before.length;
  const n = after.length;
  const width = n + 1;
  const dp = new Int32Array((m + 1) * width);

  for (let i = m - 1; i >= 0; i -= 1) {
    const bLine = before[i];
    const row = i * width;
    const nextRow = (i + 1) * width;
    for (let j = n - 1; j >= 0; j -= 1) {
      if (bLine === after[j]) {
        dp[row + j] = (dp[nextRow + j + 1] ?? 0) + 1;
      } else {
        const down = dp[nextRow + j] ?? 0;
        const right = dp[row + j + 1] ?? 0;
        dp[row + j] = down >= right ? down : right;
      }
    }
  }

  const ops: DiffOp[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (before[i] === after[j]) {
      ops.push({ kind: "equal", line: before[i] ?? "" });
      i += 1;
      j += 1;
    } else if ((dp[(i + 1) * width + j] ?? 0) >= (dp[i * width + j + 1] ?? 0)) {
      ops.push({ kind: "delete", line: before[i] ?? "" });
      i += 1;
    } else {
      ops.push({ kind: "insert", line: after[j] ?? "" });
      j += 1;
    }
  }
  while (i < m) {
    ops.push({ kind: "delete", line: before[i] ?? "" });
    i += 1;
  }
  while (j < n) {
    ops.push({ kind: "insert", line: after[j] ?? "" });
    j += 1;
  }
  return ops;
}

/** Generates a standard unified diff with line counts between `before` and `after`. */
export function unifiedDiff(
  path: string,
  before: string,
  after: string,
): { diff: string; added: number; removed: number } {
  if (before === after) {
    return { diff: "", added: 0, removed: 0 };
  }
  const beforeLines = splitFileLines(before).lines;
  const afterLines = splitFileLines(after).lines;
  const ops = diffLines(beforeLines, afterLines);

  let added = 0;
  let removed = 0;
  const changedIndices: number[] = [];
  ops.forEach((op, index) => {
    if (op.kind === "insert") {
      added += 1;
      changedIndices.push(index);
    } else if (op.kind === "delete") {
      removed += 1;
      changedIndices.push(index);
    }
  });

  if (changedIndices.length === 0) {
    return { diff: "", added: 0, removed: 0 };
  }

  const ranges: Array<[number, number]> = [];
  for (const idx of changedIndices) {
    const start = Math.max(0, idx - CONTEXT_LINES);
    const end = Math.min(ops.length - 1, idx + CONTEXT_LINES);
    const last = ranges.at(-1);
    if (last && start <= last[1] + 1) {
      last[1] = Math.max(last[1], end);
    } else {
      ranges.push([start, end]);
    }
  }

  // Track 1-based line numbers before each op for hunk headers.
  const oldPos: number[] = [];
  const newPos: number[] = [];
  let oldLine = 1;
  let newLine = 1;
  for (const op of ops) {
    oldPos.push(oldLine);
    newPos.push(newLine);
    if (op.kind !== "insert") oldLine += 1;
    if (op.kind !== "delete") newLine += 1;
  }

  const out: string[] = [`--- a/${path}`, `+++ b/${path}`];
  for (const [start, end] of ranges) {
    let oldCount = 0;
    let newCount = 0;
    const hunkLines: string[] = [];
    for (let k = start; k <= end; k += 1) {
      const op = ops[k];
      if (!op) continue;
      if (op.kind === "equal") {
        oldCount += 1;
        newCount += 1;
        hunkLines.push(` ${op.line}`);
      } else if (op.kind === "delete") {
        oldCount += 1;
        hunkLines.push(`-${op.line}`);
      } else {
        newCount += 1;
        hunkLines.push(`+${op.line}`);
      }
    }
    const oldStart = oldCount === 0 ? Math.max(0, (oldPos[start] ?? 1) - 1) : (oldPos[start] ?? 1);
    const newStart = newCount === 0 ? Math.max(0, (newPos[start] ?? 1) - 1) : (newPos[start] ?? 1);
    out.push(`@@ -${oldStart},${oldCount} +${newStart},${newCount} @@`);
    out.push(...hunkLines);
  }

  return { diff: `${out.join("\n")}\n`, added, removed };
}
