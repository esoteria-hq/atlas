// A git diff read into files, hunks and numbered lines, and what goes back out of it: one hunk's
// patch, and the review comments left on it as one message.

export type DiffLineKind = "add" | "del" | "context" | "meta";

export interface DiffLine {
  id: string;
  raw: string;
  kind: DiffLineKind;
  oldLine: number | null;
  newLine: number | null;
}

export interface DiffHunk {
  id: string;
  filePath: string;
  oldHeaderPath: string;
  newHeaderPath: string;
  header: string;
  oldStart: number;
  oldCount: number;
  newStart: number;
  newCount: number;
  revertable: boolean;
  lines: DiffLine[];
}

interface DiffFile {
  id: string;
  path: string;
  oldHeaderPath: string;
  newHeaderPath: string;
  hunks: DiffHunk[];
}

export interface DiffReviewComment {
  id: string;
  targetKey: string;
  filePath: string;
  hunkHeader: string;
  lineNumber: number | null;
  lineKind: DiffLineKind | "hunk";
  snippet: string;
  body: string;
}

const DIFF_GIT_RE = /^diff --git a\/(.+?) b\/(.+)$/;
const HUNK_HEADER_RE = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;

function stripDiffPrefix(rawPath: string, prefix: "a/" | "b/"): string {
  const clean = (rawPath.split("\t", 1)[0] ?? "").trim();
  if (clean === "/dev/null") return clean;
  return clean.startsWith(prefix) ? clean.slice(prefix.length) : clean;
}

function makeFile(path: string, index: number): DiffFile {
  return {
    id: `file-${index}:${path}`,
    path,
    oldHeaderPath: `a/${path}`,
    newHeaderPath: `b/${path}`,
    hunks: [],
  };
}

/** Parse a unified git diff into files, hunks, and numbered lines. */
export function parseUnifiedDiff(diff: string, fallbackPath?: string | null): DiffFile[] {
  if (!diff.trim()) return [];
  const rawLines = diff.split("\n");
  if (rawLines.length > 0 && rawLines[rawLines.length - 1] === "") rawLines.pop();

  const files: DiffFile[] = [];
  let currentFile: DiffFile | null = null;
  let currentHunk: DiffHunk | null = null;
  let oldCursor = 0;
  let newCursor = 0;
  let lineIndex = 0;

  const ensureFile = (hint?: string): DiffFile => {
    if (!currentFile) {
      currentFile = makeFile(hint || fallbackPath || "changes", files.length);
      files.push(currentFile);
    }
    return currentFile;
  };

  for (const raw of rawLines) {
    const gitMatch = DIFF_GIT_RE.exec(raw);
    if (gitMatch) {
      const oldRel = gitMatch[1] ?? "";
      const newRel = gitMatch[2] ?? oldRel;
      currentFile = {
        id: `file-${files.length}:${newRel}`,
        path: newRel,
        oldHeaderPath: `a/${oldRel}`,
        newHeaderPath: `b/${newRel}`,
        hunks: [],
      };
      files.push(currentFile);
      currentHunk = null;
      continue;
    }

    if (raw.startsWith("--- ") && !currentHunk) {
      const headerVal = (raw.slice(4).split("\t", 1)[0] ?? "").trim();
      const stripped = stripDiffPrefix(raw.slice(4), "a/");
      const file = ensureFile(stripped !== "/dev/null" ? stripped : undefined);
      file.oldHeaderPath = headerVal;
      if (stripped !== "/dev/null" && file.path === "changes") file.path = stripped;
      continue;
    }

    if (raw.startsWith("+++ ") && !currentHunk) {
      const headerVal = (raw.slice(4).split("\t", 1)[0] ?? "").trim();
      const stripped = stripDiffPrefix(raw.slice(4), "b/");
      const file = ensureFile(stripped !== "/dev/null" ? stripped : undefined);
      file.newHeaderPath = headerVal;
      if (stripped !== "/dev/null") file.path = stripped;
      continue;
    }

    const hunkMatch = HUNK_HEADER_RE.exec(raw);
    if (hunkMatch) {
      const file = ensureFile();
      const oldStart = Number.parseInt(hunkMatch[1] ?? "0", 10);
      const oldCount = hunkMatch[2] !== undefined ? Number.parseInt(hunkMatch[2], 10) : 1;
      const newStart = Number.parseInt(hunkMatch[3] ?? "0", 10);
      const newCount = hunkMatch[4] !== undefined ? Number.parseInt(hunkMatch[4], 10) : 1;
      oldCursor = oldStart;
      newCursor = newStart;
      currentHunk = {
        id: `${file.id}::hunk-${file.hunks.length}:${raw}`,
        filePath: file.path,
        oldHeaderPath: file.oldHeaderPath,
        newHeaderPath: file.newHeaderPath,
        header: raw,
        oldStart,
        oldCount,
        newStart,
        newCount,
        revertable: true,
        lines: [],
      };
      file.hunks.push(currentHunk);
      continue;
    }

    if (
      !currentHunk &&
      (raw.startsWith("index ") ||
        raw.startsWith("new file mode ") ||
        raw.startsWith("deleted file mode ") ||
        raw.startsWith("old mode ") ||
        raw.startsWith("new mode ") ||
        raw.startsWith("similarity index ") ||
        raw.startsWith("rename "))
    ) {
      continue;
    }

    if (!currentHunk) {
      const file = ensureFile();
      oldCursor = 1;
      newCursor = 1;
      currentHunk = {
        id: `${file.id}::hunk-${file.hunks.length}:plain`,
        filePath: file.path,
        oldHeaderPath: file.oldHeaderPath,
        newHeaderPath: file.newHeaderPath,
        header: "",
        oldStart: 1,
        oldCount: 0,
        newStart: 1,
        newCount: 0,
        revertable: false,
        lines: [],
      };
      file.hunks.push(currentHunk);
    }

    const id = `${currentHunk.id}::line-${lineIndex}`;
    lineIndex += 1;
    if (raw.startsWith("+") && !raw.startsWith("+++")) {
      currentHunk.lines.push({
        id,
        raw,
        kind: "add",
        oldLine: null,
        newLine: newCursor,
      });
      newCursor += 1;
    } else if (raw.startsWith("-") && !raw.startsWith("---")) {
      currentHunk.lines.push({
        id,
        raw,
        kind: "del",
        oldLine: oldCursor,
        newLine: null,
      });
      oldCursor += 1;
    } else if (raw.startsWith("\\")) {
      currentHunk.lines.push({
        id,
        raw,
        kind: "meta",
        oldLine: null,
        newLine: null,
      });
    } else {
      currentHunk.lines.push({
        id,
        raw,
        kind: "context",
        oldLine: oldCursor,
        newLine: newCursor,
      });
      oldCursor += 1;
      newCursor += 1;
    }
  }

  return files;
}

/** Build a valid single-hunk unified patch suitable for `git apply --reverse --unidiff-zero -`. */
export function buildHunkPatch(hunk: DiffHunk): string {
  const body = hunk.lines.map((line) => line.raw).join("\n");
  return `--- ${hunk.oldHeaderPath}\n+++ ${hunk.newHeaderPath}\n${hunk.header}\n${body}\n`;
}

/** Format all draft diff review comments into one structured turn for Atlas. */
export function formatDiffReviewComments(comments: readonly DiffReviewComment[]): string {
  const lines = ["Please address these diff review comments:"];
  comments.forEach((comment, index) => {
    const location =
      comment.lineNumber !== null
        ? `line ${comment.lineNumber}${comment.hunkHeader ? `, \`${comment.hunkHeader}\`` : ""}`
        : comment.hunkHeader
          ? `\`${comment.hunkHeader}\``
          : "hunk";
    lines.push("", `${index + 1}. \`${comment.filePath}\` (${location})`);
    if (comment.snippet.trim()) {
      lines.push(`   > ${comment.snippet.trim()}`);
    }
    lines.push(`   ${comment.body.trim()}`);
  });
  return lines.join("\n");
}
