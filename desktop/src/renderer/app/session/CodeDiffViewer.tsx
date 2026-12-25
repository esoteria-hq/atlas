// Interactive unified diff viewer for Atlas Code: parses git diffs into files, hunks, and
// numbered lines with inline line/hunk review comments and 1-click hunk revert confirmation.
import { useState } from "react";
import type { useCodeGitDiff } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { cn } from "../../lib/utils";
import { useBoxHandles } from "./box-handle";

type DiffLineKind = "add" | "del" | "context" | "meta";

interface DiffLine {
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

interface ComposerTarget {
  targetKey: string;
  filePath: string;
  hunkHeader: string;
  lineNumber: number | null;
  lineKind: DiffLineKind | "hunk";
  snippet: string;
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

function lineTone(kind: DiffLineKind): string {
  if (kind === "add") return "text-done";
  if (kind === "del") return "text-ink";
  if (kind === "meta") return "text-ink-3";
  return "text-ink-2";
}

function hunkSnippet(hunk: DiffHunk): string {
  const changed = hunk.lines.find((line) => line.kind === "add" || line.kind === "del");
  return changed?.raw ?? hunk.lines[0]?.raw ?? hunk.header;
}

const errorWords = (error: unknown, fallback: string) =>
  error instanceof Error && error.message ? error.message : fallback;

function InlineCommentComposer({
  label,
  initialValue = "",
  submitLabel = "Add comment",
  onCancel,
  onSave,
}: {
  label: string;
  initialValue?: string;
  submitLabel?: string;
  onCancel: () => void;
  onSave: (body: string) => void;
}) {
  const [value, setValue] = useState(initialValue);
  const save = () => {
    const trimmed = value.trim();
    if (!trimmed) return;
    onSave(trimmed);
  };
  return (
    <div
      data-diff-comment-composer=""
      className="flex flex-col gap-1.5 border-y border-hair bg-paper-2 px-3 py-2 font-sans"
    >
      <span className="text-faint text-ink-3">{label}</span>
      <Textarea
        aria-label="Inline review comment"
        placeholder="Leave a review comment for Atlas…"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
            event.preventDefault();
            save();
          }
        }}
      />
      <div className="flex justify-end gap-1">
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" size="sm" variant="primary" disabled={!value.trim()} onClick={save}>
          {submitLabel}
        </Button>
      </div>
    </div>
  );
}

function DraftCommentCard({
  draft,
  editing,
  onStartEdit,
  onCancelEdit,
  onSaveEdit,
  onDelete,
}: {
  draft: DiffReviewComment;
  editing: boolean;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onSaveEdit: (body: string) => void;
  onDelete: () => void;
}) {
  if (editing) {
    return (
      <InlineCommentComposer
        label={
          draft.lineNumber !== null
            ? `Editing comment on ${draft.filePath}:${draft.lineNumber}`
            : `Editing comment on ${draft.filePath}`
        }
        initialValue={draft.body}
        submitLabel="Save"
        onCancel={onCancelEdit}
        onSave={onSaveEdit}
      />
    );
  }
  return (
    <div
      data-diff-draft-comment={draft.id}
      className="flex items-start gap-2 border-y border-hair bg-paper-2 px-3 py-2 font-sans text-meta"
    >
      <div className="min-w-0 flex-1">
        <div className="text-faint text-ink-3">
          {draft.filePath}
          {draft.lineNumber !== null ? `:${draft.lineNumber}` : ""}
        </div>
        <p className="m-0 mt-0.5 whitespace-pre-wrap text-ink">{draft.body}</p>
      </div>
      <div className="flex flex-none items-center gap-1">
        <Button
          type="button"
          size="sm"
          variant="faint"
          aria-label={`Edit comment on ${draft.filePath}${draft.lineNumber !== null ? ` line ${draft.lineNumber}` : ""}`}
          onClick={onStartEdit}
        >
          Edit
        </Button>
        <Button
          type="button"
          size="sm"
          variant="faint"
          aria-label={`Delete comment on ${draft.filePath}${draft.lineNumber !== null ? ` line ${draft.lineNumber}` : ""}`}
          onClick={onDelete}
        >
          Delete
        </Button>
      </div>
    </div>
  );
}

const BLOCK_LINES = 100;

// Keeps every line in the page (Tab, screen readers), but lays out and paints only what is near
// view. It clips to its own box, so the box is as wide as the widest line.
const OUT_OF_VIEW_SKIPPED = "[content-visibility:auto] [overflow-clip-margin:8px]";

const linesHeight = (count: number) => `calc(var(--text-faint) * 1.625 * ${count})`;

/** A hunk's lines in blocks, so a long hunk is skipped piece by piece. */
function blocksOf(lines: readonly DiffLine[]): DiffLine[][] {
  const blocks: DiffLine[][] = [];
  for (let at = 0; at < lines.length; at += BLOCK_LINES)
    blocks.push(lines.slice(at, at + BLOCK_LINES));
  return blocks;
}

function DiffHunkBlock({
  hunk,
  staged,
  reverting,
  arming,
  onArm,
  onCancelArm,
  onConfirmRevert,
  draftsByTarget,
  composer,
  editingId,
  onOpenComposer,
  onCloseComposer,
  onSaveNewComment,
  onStartEdit,
  onCancelEdit,
  onUpdateDraft,
  onDeleteDraft,
}: {
  hunk: DiffHunk;
  staged: boolean;
  reverting: boolean;
  arming: boolean;
  onArm: () => void;
  onCancelArm: () => void;
  onConfirmRevert: () => void;
  draftsByTarget: ReadonlyMap<string, DiffReviewComment[]>;
  composer: ComposerTarget | null;
  editingId: string | null;
  onOpenComposer: (target: ComposerTarget) => void;
  onCloseComposer: () => void;
  onSaveNewComment: (target: ComposerTarget, body: string) => void;
  onStartEdit: (id: string) => void;
  onCancelEdit: () => void;
  onUpdateDraft: (id: string, body: string) => void;
  onDeleteDraft: (id: string) => void;
}) {
  const hunkDrafts = draftsByTarget.get(hunk.id) ?? [];
  const hunkTarget: ComposerTarget = {
    targetKey: hunk.id,
    filePath: hunk.filePath,
    hunkHeader: hunk.header,
    lineNumber: null,
    lineKind: "hunk",
    snippet: hunkSnippet(hunk),
  };

  return (
    <div
      data-diff-hunk={hunk.id}
      className={cn(OUT_OF_VIEW_SKIPPED, "flex flex-col *:w-[100cqw]")}
      style={{ containIntrinsicHeight: `auto calc(40px + ${linesHeight(hunk.lines.length)})` }}
    >
      {hunk.header && (
        <div className="flex items-center gap-2 border-y border-hair bg-paper-2 px-2.5 py-1">
          <span className="min-w-0 flex-1 truncate font-mono text-faint text-ink-3">
            {hunk.header}
          </span>
          <Button
            type="button"
            variant="faint"
            size="sm"
            aria-label={`Comment on hunk ${hunk.header}`}
            onClick={() => onOpenComposer(hunkTarget)}
          >
            <Icon name="pen" size="xs" />
            Comment on hunk
          </Button>
          {!staged && hunk.revertable && (
            <div className="flex flex-none items-center gap-1">
              {arming ? (
                <>
                  <Button
                    type="button"
                    variant="deny"
                    size="sm"
                    disabled={reverting}
                    onClick={onConfirmRevert}
                  >
                    Confirm revert?
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={reverting}
                    onClick={onCancelArm}
                  >
                    Cancel
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  variant="faint"
                  size="sm"
                  aria-label={`Revert hunk ${hunk.header}`}
                  disabled={reverting}
                  onClick={onArm}
                >
                  <Icon name="undo" size="xs" />
                  Revert hunk
                </Button>
              )}
            </div>
          )}
        </div>
      )}
      {hunkDrafts.map((draft) => (
        <DraftCommentCard
          key={draft.id}
          draft={draft}
          editing={editingId === draft.id}
          onStartEdit={() => onStartEdit(draft.id)}
          onCancelEdit={onCancelEdit}
          onSaveEdit={(body) => {
            onUpdateDraft(draft.id, body);
            onCancelEdit();
          }}
          onDelete={() => onDeleteDraft(draft.id)}
        />
      ))}
      {composer?.targetKey === hunk.id && (
        <InlineCommentComposer
          label={`Comment on ${hunk.filePath} (${hunk.header})`}
          onCancel={onCloseComposer}
          onSave={(body) => onSaveNewComment(hunkTarget, body)}
        />
      )}
      {blocksOf(hunk.lines).map((lines) => (
        <div
          key={lines[0]?.id}
          className={cn(OUT_OF_VIEW_SKIPPED, "flex w-full! flex-col *:w-[100cqw]")}
          style={{ containIntrinsicHeight: `auto ${linesHeight(lines.length)}` }}
        >
          {lines.map((line) => {
            const lineNum = line.newLine ?? line.oldLine;
            const lineTarget: ComposerTarget = {
              targetKey: line.id,
              filePath: hunk.filePath,
              hunkHeader: hunk.header,
              lineNumber: lineNum,
              lineKind: line.kind,
              snippet: line.raw,
            };
            const lineDrafts = draftsByTarget.get(line.id) ?? [];
            const interactive = line.kind !== "meta";
            return (
              <div key={line.id} data-diff-line={line.id} className="flex flex-col">
                <div
                  className={cn(
                    "group/line flex items-stretch font-mono text-faint leading-relaxed hover:bg-paper-2",
                    line.kind === "add" && "bg-done/[0.06]",
                    line.kind === "del" && "bg-paper-3/60",
                  )}
                >
                  <span className="w-8 flex-none select-none pr-1.5 text-right text-ink-3 tabular-nums">
                    {line.oldLine ?? ""}
                  </span>
                  <span className="w-8 flex-none select-none pr-1.5 text-right text-ink-3 tabular-nums">
                    {line.newLine ?? ""}
                  </span>
                  {interactive ? (
                    <button
                      type="button"
                      data-raw="chip"
                      aria-label={`Comment on line ${lineNum ?? ""}`}
                      title="Add inline review comment"
                      onClick={() => onOpenComposer(lineTarget)}
                      className="flex w-5 flex-none items-center justify-center text-ink-3 opacity-0 transition-opacity group-hover/line:opacity-100 hover:text-ink focus-visible:opacity-100"
                    >
                      +
                    </button>
                  ) : (
                    <span className="w-5 flex-none" aria-hidden="true" />
                  )}
                  {interactive ? (
                    <button
                      type="button"
                      data-raw="row"
                      onClick={() => onOpenComposer(lineTarget)}
                      className="min-w-0 flex-1 whitespace-pre px-1.5 text-left outline-none focus-visible:ring-1 focus-visible:ring-ink"
                    >
                      <span className={lineTone(line.kind)}>{line.raw || " "}</span>
                    </button>
                  ) : (
                    <span
                      className={cn("min-w-0 flex-1 whitespace-pre px-1.5", lineTone(line.kind))}
                    >
                      {line.raw || " "}
                    </span>
                  )}
                </div>
                {lineDrafts.map((draft) => (
                  <DraftCommentCard
                    key={draft.id}
                    draft={draft}
                    editing={editingId === draft.id}
                    onStartEdit={() => onStartEdit(draft.id)}
                    onCancelEdit={onCancelEdit}
                    onSaveEdit={(body) => {
                      onUpdateDraft(draft.id, body);
                      onCancelEdit();
                    }}
                    onDelete={() => onDeleteDraft(draft.id)}
                  />
                ))}
                {composer?.targetKey === line.id && (
                  <InlineCommentComposer
                    label={`Comment on ${hunk.filePath}${lineNum !== null ? `:${lineNum}` : ""}`}
                    onCancel={onCloseComposer}
                    onSave={(body) => onSaveNewComment(lineTarget, body)}
                  />
                )}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

export function CodeDiffViewer({
  path,
  staged,
  read,
  drafts,
  onAddDraft,
  onUpdateDraft,
  onDeleteDraft,
  onRevertHunk,
  reverting = false,
  onComment,
}: {
  path: string | null;
  staged: boolean;
  read: ReturnType<typeof useCodeGitDiff>;
  drafts: readonly DiffReviewComment[];
  onAddDraft: (draft: DiffReviewComment) => void;
  onUpdateDraft: (id: string, body: string) => void;
  onDeleteDraft: (id: string) => void;
  onRevertHunk?: (hunk: DiffHunk, patch: string) => Promise<void>;
  reverting?: boolean;
  onComment?: ((text: string) => void) | undefined;
}) {
  const box = useBoxHandles();
  const [commenting, setCommenting] = useState(false);
  const [note, setNote] = useState("");
  const [composer, setComposer] = useState<ComposerTarget | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [armingHunkId, setArmingHunkId] = useState<string | null>(null);

  const sendQuickNote = () => {
    const words = note.trim();
    if (!words) return;
    const text = path ? `Review note on \`${path}\`: ${words}` : `Review note: ${words}`;
    if (onComment) onComment(text);
    else if (box?.put(text, path ? `Note on ${path}` : "Review note")) box.focus();
    else {
      void navigator.clipboard?.writeText(text);
      toast("Copied the note. Paste it into your message.");
    }
    setNote("");
    setCommenting(false);
  };

  if (read.isError) {
    return (
      <p role="alert" className="m-0 text-meta text-ink-3">
        {errorWords(read.error, "Atlas couldn't read this diff.")}
      </p>
    );
  }
  if (!read.data) return <Skeleton />;

  const { diff, truncated } = read.data;
  const files = parseUnifiedDiff(diff, path);
  const draftsByTarget = new Map<string, DiffReviewComment[]>();
  for (const draft of drafts) {
    const list = draftsByTarget.get(draft.targetKey) ?? [];
    list.push(draft);
    draftsByTarget.set(draft.targetKey, list);
  }

  const saveNewComment = (target: ComposerTarget, body: string) => {
    onAddDraft({
      id: crypto.randomUUID(),
      ...target,
      body,
    });
    setComposer(null);
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-mono text-faint text-ink-3">
          {path ?? "All files"}
        </span>
        <Button
          variant="faint"
          size="sm"
          aria-pressed={commenting}
          onClick={() => setCommenting((open) => !open)}
        >
          <Icon name="pen" size="xs" />
          Comment
        </Button>
      </div>
      {commenting && (
        <div className="flex flex-col gap-1.5">
          <Textarea
            aria-label="Review note"
            placeholder={path ? `A note on ${path} for Atlas` : "A note on these changes for Atlas"}
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
          <div className="flex justify-end gap-1">
            <Button size="sm" variant="ghost" onClick={() => setCommenting(false)}>
              Cancel
            </Button>
            <Button size="sm" variant="primary" disabled={!note.trim()} onClick={sendQuickNote}>
              Send to Atlas Code
            </Button>
          </div>
        </div>
      )}
      {truncated && (
        <p className="m-0 text-faint text-ink-3">
          Diff output was shortened to keep this view fast.
        </p>
      )}
      {files.length === 0 ? (
        <p className="m-0 text-meta text-ink-3">No diff to show here.</p>
      ) : (
        <div
          role="region"
          aria-label="Unified diff"
          className="@container flex flex-col overflow-x-auto rounded-md border border-hair bg-paper"
        >
          <div className="flex w-max min-w-full flex-col">
            {/* Every line's words, unseen, so the box keeps the widest line's width. */}
            <div
              data-diff-width=""
              aria-hidden="true"
              className="invisible h-0 overflow-hidden pl-[90px] font-mono text-faint whitespace-pre select-none"
            >
              {files
                .flatMap((file) => file.hunks.flatMap((hunk) => hunk.lines.map((line) => line.raw)))
                .join("\n")}
            </div>
            {files.map((file) => (
              <div key={file.id} data-diff-file={file.path} className="flex flex-col">
                {(files.length > 1 || path === null) && (
                  <div className="w-[100cqw] border-b border-hair bg-paper-2 px-2.5 py-1 font-mono text-faint font-medium text-ink">
                    {file.path}
                  </div>
                )}
                {file.hunks.map((hunk) => (
                  <DiffHunkBlock
                    key={hunk.id}
                    hunk={hunk}
                    staged={staged}
                    reverting={reverting}
                    arming={armingHunkId === hunk.id}
                    onArm={() => setArmingHunkId(hunk.id)}
                    onCancelArm={() => setArmingHunkId(null)}
                    onConfirmRevert={() => {
                      setArmingHunkId(null);
                      if (onRevertHunk) void onRevertHunk(hunk, buildHunkPatch(hunk));
                    }}
                    draftsByTarget={draftsByTarget}
                    composer={composer}
                    editingId={editingId}
                    onOpenComposer={(target) => {
                      setEditingId(null);
                      setComposer(target);
                    }}
                    onCloseComposer={() => setComposer(null)}
                    onSaveNewComment={saveNewComment}
                    onStartEdit={(id) => {
                      setComposer(null);
                      setEditingId(id);
                    }}
                    onCancelEdit={() => setEditingId(null)}
                    onUpdateDraft={onUpdateDraft}
                    onDeleteDraft={onDeleteDraft}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/** Docked summary bar shown whenever 1 or more inline diff review comments are staged. */
export function DiffReviewBar({
  count,
  sending,
  onClear,
  onSend,
}: {
  count: number;
  sending: boolean;
  onClear: () => void;
  onSend: () => void;
}) {
  if (count === 0) return null;
  const label = `${count} review ${count === 1 ? "comment" : "comments"}`;
  return (
    <div
      data-diff-review-bar=""
      className="flex flex-none items-center gap-2 border-t border-hair bg-paper-2 px-3 py-2 text-meta"
    >
      <span className="min-w-0 flex-1 font-medium text-ink">{label}</span>
      <Button type="button" size="sm" variant="ghost" disabled={sending} onClick={onClear}>
        Clear
      </Button>
      <Button type="button" size="sm" variant="primary" disabled={sending} onClick={onSend}>
        Send to Atlas
      </Button>
    </div>
  );
}
