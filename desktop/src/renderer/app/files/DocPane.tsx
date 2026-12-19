// A Doc in the side pane, edited by the user and Atlas in versions
// (docs/adr/2026-11-02-docs-are-edited-by-the-user-and-atlas-in-versions.md).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { DocReviewComment, DocView } from "../../../contract/generated";
import type { OpenFile } from "../../api/files";
import { useFilesApi } from "../../api/published-files";
import { Markdown } from "../../components/markdown";
import { ReadFailed } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { FOLLOW_MS } from "./CanvasFrame";
import { useCanvasHost } from "./canvas-host";
import { CommentDraftBox, type QueuedComment, ReviewCommentsTray } from "./ReviewCommentsTray";
import { VersionDiffView } from "./VersionDiffView";
import { VersionHistoryBar } from "./VersionHistoryBar";

const BLOCK_SELECTOR = "p, li, h1, h2, h3, h4, h5, h6, blockquote, tr, pre";
const MAX_QUOTE = 500;

function selectedTextIn(container: HTMLElement | null): string {
  if (!container) return "";
  const selection = window.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return "";
  const range = selection.getRangeAt(0);
  if (!container.contains(range.commonAncestorContainer)) return "";
  return selection.toString().trim().slice(0, MAX_QUOTE);
}

export function DocPane({ file }: { file: OpenFile }) {
  return <DocPaneBody key={file.id} file={file} />;
}

function DocPaneBody({ file }: { file: OpenFile }) {
  const filesApi = useFilesApi();
  const queries = useQueryClient();
  const host = useCanvasHost();
  const bodyRef = useRef<HTMLDivElement>(null);
  const [editing, setEditing] = useState(false);
  const [viewingVersion, setViewingVersion] = useState<number | null>(null);
  const [showingDiff, setShowingDiff] = useState(false);
  const [compareFromOverride, setCompareFromOverride] = useState<number | null>(null);
  const [restoring, setRestoring] = useState(false);
  const [commenting, setCommenting] = useState(false);
  const [draftQuote, setDraftQuote] = useState<string | null>(null);
  const [comments, setComments] = useState<QueuedComment[]>([]);

  const versionsQuery = useQuery({
    queryKey: ["doc-versions", file.id],
    queryFn: () => filesApi.docVersions(file.id),
    refetchInterval: (query) =>
      editing || viewingVersion !== null || query.state.status === "error" ? false : FOLLOW_MS,
  });

  const doc = useQuery({
    queryKey: viewingVersion === null ? ["doc", file.id] : ["doc", file.id, viewingVersion],
    queryFn: () => filesApi.doc(file.id, viewingVersion ?? undefined),
    // Atlas's changes show while it is read; an edit in progress isn't moved under the user.
    refetchInterval: (query) =>
      editing || viewingVersion !== null || query.state.status === "error" ? false : FOLLOW_MS,
  });

  const shown = doc.data;
  const versions = versionsQuery.data?.versions ?? [];
  const sortedVersions = [...versions].sort((a, b) => a.version - b.version);
  const latestVersion = sortedVersions.at(-1)?.version ?? shown?.version ?? 1;
  const currentVersion = shown?.version ?? viewingVersion ?? latestVersion;
  const isOlder =
    viewingVersion !== null &&
    shown !== undefined &&
    shown !== null &&
    shown.version < latestVersion;

  const previousVersion =
    [...sortedVersions].reverse().find((entry) => entry.version < currentVersion)?.version ??
    sortedVersions.find((entry) => entry.version !== currentVersion)?.version ??
    currentVersion;
  const compareFrom =
    compareFromOverride !== null &&
    compareFromOverride !== currentVersion &&
    sortedVersions.some((entry) => entry.version === compareFromOverride)
      ? compareFromOverride
      : previousVersion;

  const diffQuery = useQuery({
    queryKey: ["doc-diff", file.id, compareFrom, currentVersion],
    queryFn: () => filesApi.docDiff(file.id, compareFrom, currentVersion),
    enabled: showingDiff && compareFrom !== currentVersion,
  });

  if (doc.isError)
    return <ReadFailed what="this Doc" onRetry={() => void doc.refetch()} busy={doc.isFetching} />;
  if (shown === null)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        This Doc isn&apos;t kept any more.
      </p>
    );
  if (!shown)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        Opening the Doc
      </p>
    );
  if (editing)
    return (
      <DocEditor
        fileId={file.id}
        doc={shown}
        newest={async () => (await doc.refetch()).data ?? null}
        done={() => setEditing(false)}
      />
    );

  const canComment = !isOlder && !showingDiff && Boolean(host?.applyComments);

  const restore = () => {
    if (restoring) return;
    setRestoring(true);
    filesApi
      .saveDoc(file.id, shown.body, latestVersion)
      .then((answer) => {
        if (answer.refused) {
          toast(answer.refused);
          return;
        }
        if (answer.doc) queries.setQueryData(["doc", file.id], answer.doc);
        void queries.invalidateQueries({ queryKey: ["doc", file.id] });
        void queries.invalidateQueries({ queryKey: ["doc-versions", file.id] });
        setViewingVersion(null);
        setShowingDiff(false);
      })
      .catch(() => toast("Atlas couldn't restore that version. Try again."))
      .finally(() => setRestoring(false));
  };

  const toggleComment = () => {
    if (!commenting) {
      const picked = selectedTextIn(bodyRef.current);
      setCommenting(true);
      if (picked) setDraftQuote(picked);
      return;
    }
    setCommenting(false);
    setDraftQuote(null);
  };

  const pickSelection = () => {
    if (!commenting) return;
    const picked = selectedTextIn(bodyRef.current);
    if (picked) setDraftQuote(picked);
  };

  const pickBlock = (target: EventTarget | null) => {
    if (!commenting) return;
    const picked = selectedTextIn(bodyRef.current);
    if (picked) {
      setDraftQuote(picked);
      return;
    }
    if (!(target instanceof Element)) return;
    const block = target.closest(BLOCK_SELECTOR);
    if (!block || !bodyRef.current?.contains(block)) return;
    const text = (block.textContent ?? "").trim().slice(0, MAX_QUOTE);
    if (text) setDraftQuote(text);
  };

  const addComment = (note: string) => {
    if (draftQuote === null) return;
    const payload: DocReviewComment = {
      kind: "doc",
      file_id: file.id,
      quote: draftQuote,
      note,
      version: shown.version,
    };
    setComments((prev) => [
      ...prev,
      {
        id: crypto.randomUUID(),
        targetLabel: `v${shown.version}`,
        snippet: draftQuote,
        note,
        payload,
      },
    ]);
    setDraftQuote(null);
  };

  const applyComments = () => {
    if (!host?.applyComments || comments.length === 0) return;
    const count = comments.length;
    const summary =
      count === 1
        ? `Apply 1 comment to ${shown.title}`
        : `Apply ${count} comments to ${shown.title}`;
    if (
      host.applyComments(
        summary,
        comments.map((item) => item.payload),
      )
    ) {
      setComments([]);
      setDraftQuote(null);
      setCommenting(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2 text-meta text-ink-3">
        <span>
          {isOlder
            ? `Viewing v${shown.version} of ${latestVersion}`
            : shown.by === "user"
              ? "You edited it last"
              : "Atlas wrote it last"}
        </span>
        <div className="ml-auto flex items-center gap-1.5">
          {isOlder ? (
            <Button type="button" variant="quiet" size="sm" disabled={restoring} onClick={restore}>
              Restore v{shown.version}
            </Button>
          ) : (
            <>
              {canComment && (
                <Button
                  type="button"
                  variant="quiet"
                  size="sm"
                  aria-pressed={commenting}
                  onClick={toggleComment}
                >
                  Comment
                </Button>
              )}
              <Button
                type="button"
                variant="quiet"
                size="sm"
                onClick={() => {
                  setShowingDiff(false);
                  setCommenting(false);
                  setDraftQuote(null);
                  setEditing(true);
                }}
              >
                Edit
              </Button>
            </>
          )}
        </div>
      </div>
      {versions.length > 1 && (
        <VersionHistoryBar
          versions={versions}
          currentVersion={currentVersion}
          showingDiff={showingDiff}
          compareFrom={compareFrom}
          onSelectVersion={(version) => {
            const next = version === latestVersion ? null : version;
            setViewingVersion(next);
            setShowingDiff(false);
            if (next !== null) {
              setCommenting(false);
              setDraftQuote(null);
            }
          }}
          onToggleDiff={() => {
            setShowingDiff((was) => !was);
            setCommenting(false);
            setDraftQuote(null);
          }}
          onChangeCompareFrom={(version) => setCompareFromOverride(version)}
        />
      )}
      {canComment && commenting && (
        <p role="status" className="m-0 text-faint text-ink-3">
          Highlight text or click any paragraph to add a comment
        </p>
      )}
      {showingDiff ? (
        <VersionDiffView
          fromVersion={compareFrom}
          toVersion={currentVersion}
          diff={diffQuery.data?.diff}
          isLoading={diffQuery.isPending}
          isError={diffQuery.isError}
          onRetry={() => void diffQuery.refetch()}
          onBack={() => setShowingDiff(false)}
        />
      ) : (
        <>
          <div
            ref={bodyRef}
            onMouseUp={pickSelection}
            onClick={(event) => pickBlock(event.target)}
            className={cn(
              commenting &&
                "[&_blockquote]:cursor-pointer [&_h1]:cursor-pointer [&_h2]:cursor-pointer [&_h3]:cursor-pointer [&_li]:cursor-pointer [&_p]:cursor-pointer [&_pre]:cursor-pointer [&_tr]:cursor-pointer",
            )}
          >
            <Markdown text={shown.body} variant="document" />
          </div>
          {canComment && draftQuote !== null && (
            <CommentDraftBox
              targetLabel={`Doc v${shown.version}`}
              snippet={draftQuote}
              onAdd={addComment}
              onCancel={() => setDraftQuote(null)}
            />
          )}
          {!isOlder && (
            <ReviewCommentsTray
              comments={comments}
              onRemove={(id) => setComments((prev) => prev.filter((item) => item.id !== id))}
              onClear={() => setComments([])}
              onApply={applyComments}
            />
          )}
        </>
      )}
    </div>
  );
}

function DocEditor({
  fileId,
  doc,
  newest,
  done,
}: {
  fileId: string;
  doc: DocView;
  newest: () => Promise<DocView | null>;
  done: () => void;
}) {
  const filesApi = useFilesApi();
  const queries = useQueryClient();
  const [from, setFrom] = useState(doc.version);
  const [text, setText] = useState(doc.body);
  const [saving, setSaving] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const save = () => {
    setSaving(true);
    setRefused(null);
    filesApi
      .saveDoc(fileId, text, from)
      .then((answer) => {
        if (answer.refused) return setRefused(answer.refused);
        queries.setQueryData(["doc", fileId], answer.doc);
        void queries.invalidateQueries({ queryKey: ["doc-versions", fileId] });
        done();
      })
      .catch(() => setRefused("Atlas couldn't save it. Try again."))
      .finally(() => setSaving(false));
  };
  const openNewest = () =>
    void newest().then((now) => {
      if (!now) return;
      setFrom(now.version);
      setText(now.body);
      setRefused(null);
    });
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <textarea
        data-raw="editor"
        aria-label={doc.title}
        className="min-h-[50vh] w-full flex-1 resize-none rounded-[6px] bg-paper-2 p-3 font-mono text-meta text-ink shadow-lift"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      {refused && (
        <p role="alert" className="m-0 text-meta text-ink-2">
          {refused}
        </p>
      )}
      <div className="flex items-center gap-2">
        {refused && (
          <Button variant="quiet" size="sm" onClick={openNewest}>
            Open its newest version
          </Button>
        )}
        <Button variant="quiet" size="sm" className="ml-auto" onClick={done}>
          Cancel
        </Button>
        <Button size="sm" disabled={saving} onClick={save}>
          Save
        </Button>
      </div>
    </div>
  );
}
