// A unified git patch read into files, hunks and numbered lines for the Code workspace's Diff
// Drawer, with git's own plumbing (`diff --git`, `index`, `---`/`+++`, modes) left out.
import type { CodingJobFileChange } from "../../../contract/generated";

type DiffLineKind = "ctx" | "add" | "del";

export interface DiffLine {
  kind: DiffLineKind;
  /** Its number in the file before the change; null for an added line. */
  oldLine: number | null;
  /** Its number in the file after the change; null for a removed line. */
  newLine: number | null;
  /** The line's code, without the patch's leading `+`, `-` or space. */
  text: string;
}

interface DiffHunk {
  /** Where the hunk sits, as the user reads it: the enclosing function git names, else its line. */
  header: string;
  oldStart: number;
  newStart: number;
  lines: DiffLine[];
}

type DiffFileStatus = "modified" | "added" | "deleted" | "renamed";

export interface DiffFile {
  path: string;
  /** The path it had before a rename; null otherwise. */
  oldPath: string | null;
  status: DiffFileStatus;
  added: number;
  removed: number;
  binary: boolean;
  hunks: DiffHunk[];
}

const HUNK_RE = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$/;
const DIFF_GIT_RE = /^diff --git (?:"?a\/)?(.+?)"? (?:"?b\/)?(.+?)"?$/;

function stripSide(path: string): string | null {
  const bare = path.trim().replace(/\t.*$/, "");
  if (bare === "/dev/null") return null;
  return bare.replace(/^"?[ab]\//, "").replace(/"$/, "");
}

interface Open {
  file: DiffFile;
  hunk: DiffHunk | null;
  oldLeft: number;
  newLeft: number;
  oldAt: number;
  newAt: number;
}

/** Reads a unified patch (`git diff` output) into its files, oldest line first in each hunk. */
export function parsePatch(patch: string): DiffFile[] {
  if (!patch.trim()) return [];
  const raw = patch.replace(/\r\n/g, "\n").split("\n");
  const files: DiffFile[] = [];
  let open: Open | null = null;

  const begin = (path: string, oldPath: string | null): Open => {
    const file: DiffFile = {
      path,
      oldPath,
      status: "modified",
      added: 0,
      removed: 0,
      binary: false,
      hunks: [],
    };
    files.push(file);
    return { file, hunk: null, oldLeft: 0, newLeft: 0, oldAt: 0, newAt: 0 };
  };

  for (let at = 0; at < raw.length; at++) {
    const line = raw[at] ?? "";
    const inHunk = open?.hunk && (open.oldLeft > 0 || open.newLeft > 0);

    if (line.startsWith("diff --git ")) {
      const match = DIFF_GIT_RE.exec(line);
      const after = match?.[2] ?? line.slice("diff --git ".length);
      const before = match?.[1] ?? after;
      open = begin(after, before !== after ? before : null);
      continue;
    }

    if (open && inHunk && open.hunk) {
      const hunk = open.hunk;
      if (line.startsWith("+")) {
        hunk.lines.push({ kind: "add", oldLine: null, newLine: open.newAt, text: line.slice(1) });
        open.newAt += 1;
        open.newLeft -= 1;
        open.file.added += 1;
        continue;
      }
      if (line.startsWith("-")) {
        hunk.lines.push({ kind: "del", oldLine: open.oldAt, newLine: null, text: line.slice(1) });
        open.oldAt += 1;
        open.oldLeft -= 1;
        open.file.removed += 1;
        continue;
      }
      if (line.startsWith(" ") || line === "") {
        // A blank line is a context line whose leading space an editor or a tool trimmed.
        if (line === "" && at === raw.length - 1) continue;
        hunk.lines.push({
          kind: "ctx",
          oldLine: open.oldAt,
          newLine: open.newAt,
          text: line.slice(1),
        });
        open.oldAt += 1;
        open.newAt += 1;
        open.oldLeft -= 1;
        open.newLeft -= 1;
        continue;
      }
      if (line.startsWith("\\")) continue;
    }

    const hunkMatch = HUNK_RE.exec(line);
    if (hunkMatch) {
      open ??= begin("changes", null);
      const oldStart = Number(hunkMatch[1]);
      const newStart = Number(hunkMatch[3]);
      const section = (hunkMatch[5] ?? "").trim();
      const hunk: DiffHunk = {
        header: section || `Line ${newStart}`,
        oldStart,
        newStart,
        lines: [],
      };
      open.file.hunks.push(hunk);
      open.hunk = hunk;
      open.oldAt = oldStart;
      open.newAt = newStart;
      open.oldLeft = hunkMatch[2] === undefined ? 1 : Number(hunkMatch[2]);
      open.newLeft = hunkMatch[4] === undefined ? 1 : Number(hunkMatch[4]);
      // A hunk whose counts say nothing is left (a hand-made patch) still takes its lines.
      if (open.oldLeft === 0 && open.newLeft === 0) open.newLeft = Number.POSITIVE_INFINITY;
      continue;
    }

    if (line.startsWith("\\")) continue;

    if (line.startsWith("--- ")) {
      const before = stripSide(line.slice(4));
      const next = raw[at + 1] ?? "";
      if (!open || open.file.hunks.length > 0) {
        const after = next.startsWith("+++ ") ? stripSide(next.slice(4)) : null;
        open = begin(after ?? before ?? "changes", null);
      }
      if (before === null) open.file.status = "added";
      continue;
    }

    if (line.startsWith("+++ ")) {
      const after = stripSide(line.slice(4));
      if (!open) open = begin(after ?? "changes", null);
      if (after === null) open.file.status = "deleted";
      else open.file.path = after;
      continue;
    }

    if (!open) continue;
    if (line.startsWith("new file mode")) open.file.status = "added";
    else if (line.startsWith("deleted file mode")) open.file.status = "deleted";
    else if (line.startsWith("rename from ")) {
      open.file.oldPath = line.slice("rename from ".length).trim();
      open.file.status = "renamed";
    } else if (line.startsWith("rename to ")) {
      open.file.path = line.slice("rename to ".length).trim();
      open.file.status = "renamed";
    } else if (line.startsWith("Binary files ") || line.startsWith("GIT binary patch")) {
      open.file.binary = true;
    }
    // Anything else outside a hunk (`index …`, modes, similarity) is git's plumbing: left out.
  }

  for (const file of files) {
    if (file.status === "modified" && file.oldPath && file.oldPath !== file.path)
      file.status = "renamed";
    if (file.oldPath === file.path) file.oldPath = null;
  }
  return files;
}

/**
 * The drawer's files: the engine's changed-file list (its counts are git's own) joined with the
 * patch's hunks, in the list's order, then any file the patch has that the list left out.
 */
export function joinChanges(
  listed: readonly CodingJobFileChange[],
  parsed: readonly DiffFile[],
): DiffFile[] {
  const byPath = new Map(parsed.map((file) => [file.path, file]));
  const seen = new Set<string>();
  const joined: DiffFile[] = listed.map((change) => {
    seen.add(change.path);
    const read = byPath.get(change.path);
    return {
      path: change.path,
      oldPath: read?.oldPath ?? null,
      status: read?.status ?? "modified",
      added: change.added ?? read?.added ?? 0,
      removed: change.removed ?? read?.removed ?? 0,
      binary: change.binary ?? read?.binary ?? false,
      hunks: read?.hunks ?? [],
    };
  });
  for (const file of parsed) if (!seen.has(file.path)) joined.push(file);
  return joined;
}

/** A path split for display: its folder (dimmed) and its file name (in full ink). */
export function splitPath(path: string): { dir: string; name: string } {
  const cut = path.lastIndexOf("/");
  return cut < 0
    ? { dir: "", name: path }
    : { dir: path.slice(0, cut + 1), name: path.slice(cut + 1) };
}
