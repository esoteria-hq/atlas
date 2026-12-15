// A Canvas in the side pane, drawn by the kit in a sealed frame (main/canvas-frames.ts).
import { useStore } from "@nanostores/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type ReactNode,
  use,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { createPortal } from "react-dom";
import { answerOf, EngineError } from "../../../shared/engine-client";
import { cn } from "../../lib/utils";
import { $resolvedTheme } from "../../store/theme";
import { useNavigator } from "../../store/nav";
import { useEngine } from "../../api/engine-context";
import type { OpenFile } from "../../api/files";
import { useFilesApi } from "../../api/published-files";
import { ROUTINES_KEY } from "../../api/routines";
import { Icon } from "../../components/icon";
import { ReadFailed } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import type {
  CanvasFeedbackRating,
  CanvasReviewComment,
  CanvasView,
  RoutineRunStatus,
} from "../../../contract/generated";
import {
  type CanvasLinkedRoutine,
  canvasRoutineMeta,
  frameSaid,
  hasNewerUpdate,
  updateKeyOf,
  useCanvasHost,
} from "./canvas-host";
import { LiveBar, useLiveSources } from "./canvas-live";
import { canvasQuery, type Drawing, useCanvasFrames } from "./kept-canvas-frames";
import { PaneTools } from "../side-pane/pane-tools";
import { CommentDraftBox, type QueuedComment, ReviewCommentsTray } from "./ReviewCommentsTray";
import { VersionDiffView } from "./VersionDiffView";
import { VersionHistoryBar } from "./VersionHistoryBar";

export const FOLLOW_MS = 15_000;

type SyncAction =
  | { kind: "clear" }
  | { kind: "apply"; canvas: CanvasView; nextVersion: number | null }
  | { kind: "pending"; canvas: CanvasView }
  | { kind: "clear_pending" }
  | { kind: "sync_meta"; canvas: CanvasView }
  | null;

function nextDisplaySync(opts: {
  incoming: CanvasView | null | undefined;
  displayed: CanvasView | null;
  pending: CanvasView | null;
  dismissedKey: string | null;
  viewingVersion: number | null;
  syncedVersion: number | null;
}): SyncAction {
  const { incoming, displayed, pending, dismissedKey, viewingVersion, syncedVersion } = opts;
  if (incoming === undefined) return null;
  if (incoming === null) {
    return displayed !== null || pending !== null || dismissedKey !== null
      ? { kind: "clear" }
      : null;
  }
  const switched =
    viewingVersion !== syncedVersion &&
    (viewingVersion === null || incoming.version === viewingVersion);
  if (displayed === null || displayed.canvas_id !== incoming.canvas_id || switched) {
    return { kind: "apply", canvas: incoming, nextVersion: viewingVersion };
  }
  if (viewingVersion !== null) {
    const sameContent =
      incoming.version !== viewingVersion ||
      incoming === displayed ||
      JSON.stringify(incoming) === JSON.stringify(displayed);
    return sameContent ? null : { kind: "sync_meta", canvas: incoming };
  }
  if (!hasNewerUpdate(displayed, incoming)) {
    const changed =
      incoming !== displayed && JSON.stringify(incoming) !== JSON.stringify(displayed);
    return changed
      ? { kind: "sync_meta", canvas: incoming }
      : pending !== null
        ? { kind: "clear_pending" }
        : null;
  }
  const key = updateKeyOf(incoming);
  if (dismissedKey === key) return pending !== null ? { kind: "clear_pending" } : null;
  if (pending !== null && updateKeyOf(pending) === key) return null;
  return { kind: "pending", canvas: incoming };
}

export function CanvasFrame({ file }: { file: OpenFile }) {
  return <CanvasFrameBody key={file.id} file={file} />;
}

function CanvasFrameBody({ file }: { file: OpenFile }) {
  const filesApi = useFilesApi();
  const frames = useCanvasFrames();
  const engine = useEngine();
  const navigator = useNavigator();
  const queryClient = useQueryClient();
  const theme = useStore($resolvedTheme);
  const [viewingVersion, setViewingVersion] = useState<number | null>(null);
  const [showingDiff, setShowingDiff] = useState(false);
  const [compareFromOverride, setCompareFromOverride] = useState<number | null>(null);
  const [comments, setComments] = useState<QueuedComment[]>([]);
  const [displayedCanvas, setDisplayedCanvas] = useState<CanvasView | null>(null);
  const [pendingUpdate, setPendingUpdate] = useState<CanvasView | null>(null);
  const [dismissedKey, setDismissedKey] = useState<string | null>(null);
  const [syncedVersion, setSyncedVersion] = useState<number | null>(null);
  const [runningRoutineId, setRunningRoutineId] = useState<string | null>(null);
  const lastScrollYRef = useRef(0);
  const pendingScrollToRef = useRef<number | null>(null);

  const versionsQuery = useQuery({
    queryKey: ["canvas-versions", file.id],
    queryFn: () => filesApi.canvasVersions(file.id),
    refetchInterval: (query) =>
      viewingVersion !== null || query.state.status === "error" ? false : FOLLOW_MS,
  });

  // A follow-up or a routine writes a new version while it is open; the pane follows it.
  const canvas = useQuery({
    ...canvasQuery(filesApi, file.id, viewingVersion ?? undefined),
    refetchInterval: (query) =>
      viewingVersion !== null || query.state.status === "error" ? false : FOLLOW_MS,
  });

  const incoming = canvas.data;
  const sync = nextDisplaySync({
    incoming,
    displayed: displayedCanvas,
    pending: pendingUpdate,
    dismissedKey,
    viewingVersion,
    syncedVersion,
  });
  if (sync?.kind === "clear") {
    if (displayedCanvas !== null) setDisplayedCanvas(null);
    if (pendingUpdate !== null) setPendingUpdate(null);
    if (dismissedKey !== null) setDismissedKey(null);
  } else if (sync?.kind === "apply") {
    if (displayedCanvas !== sync.canvas) setDisplayedCanvas(sync.canvas);
    if (pendingUpdate !== null) setPendingUpdate(null);
    if (dismissedKey !== null) setDismissedKey(null);
    if (syncedVersion !== sync.nextVersion) setSyncedVersion(sync.nextVersion);
  } else if (sync?.kind === "pending") {
    setPendingUpdate(sync.canvas);
    if (dismissedKey !== null) setDismissedKey(null);
  } else if (sync?.kind === "clear_pending") {
    setPendingUpdate(null);
  } else if (sync?.kind === "sync_meta") {
    if (pendingUpdate !== null) setPendingUpdate(null);
    setDisplayedCanvas(sync.canvas);
  }

  const shown = incoming === null ? null : (displayedCanvas ?? incoming);
  const drawn = useQuery({
    queryKey: ["canvas-drawing", shown?.canvas_id, shown?.file_id, shown?.version, theme],
    queryFn: () => (shown ? frames.draw(shown, theme) : null),
    initialData: () => (shown ? frames.drawn(shown, theme) : undefined),
    enabled: shown !== undefined && shown !== null,
    staleTime: Infinity,
    gcTime: 0,
    // A frame is a DOM object: structural sharing must not copy it.
    structuralSharing: false,
  });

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
    queryKey: ["canvas-diff", file.id, compareFrom, currentVersion],
    queryFn: () => filesApi.canvasDiff(file.id, compareFrom, currentVersion),
    enabled: showingDiff && compareFrom !== currentVersion,
  });

  if (canvas.isError)
    return (
      <ReadFailed
        what="this Canvas"
        onRetry={() => void canvas.refetch()}
        busy={canvas.isFetching}
      />
    );
  if (drawn.isError)
    return (
      <p role="alert" className="m-0 text-meta text-ink-2">
        This Canvas can&apos;t be shown right now.
      </p>
    );
  if (shown === null)
    return (
      <p role="status" className="m-0 text-meta text-ink-3">
        This Canvas isn&apos;t kept any more.
      </p>
    );
  const drawing = drawn.data;
  if (!shown || !drawing) return <Outline />;

  const applyPendingUpdate = () => {
    if (!pendingUpdate) return;
    if (pendingUpdate.version !== shown.version || pendingUpdate.file_id !== shown.file_id) {
      pendingScrollToRef.current = lastScrollYRef.current;
    }
    setDisplayedCanvas(pendingUpdate);
    setPendingUpdate(null);
    setDismissedKey(null);
  };

  const dismissPendingUpdate = () => {
    if (!pendingUpdate) return;
    setDismissedKey(updateKeyOf(pendingUpdate));
    setPendingUpdate(null);
  };

  const runRoutine = (routineId: string, label: string) => {
    if (runningRoutineId !== null) return;
    setRunningRoutineId(routineId);
    engine
      .once("routine.run", { routine_id: routineId, dry_run: false })
      .then(answerOf)
      .then((result) => {
        const message =
          result.status === "nothing"
            ? (result.said ?? "There's nothing for it to run on now.")
            : routineRunWords(label, result.status);
        toast(message);
        void queryClient.invalidateQueries({ queryKey: ["canvas", file.id] });
        void queryClient.invalidateQueries({ queryKey: ["canvas-versions", file.id] });
        void queryClient.invalidateQueries({ queryKey: ROUTINES_KEY });
      })
      .catch((error: unknown) => {
        toast(
          error instanceof EngineError
            ? error.message
            : `Atlas couldn't start ${label}. Try again.`,
        );
      })
      .finally(() => {
        setRunningRoutineId(null);
      });
  };

  const onScrollY = (y: number) => {
    lastScrollYRef.current = y;
  };

  const takeScrollTarget = (): number | null => {
    const target = pendingScrollToRef.current;
    pendingScrollToRef.current = null;
    return target;
  };

  const session = file.madeBy && "askSession" in file.madeBy ? file.madeBy.askSession : null;
  const versionBar =
    versions.length > 1 ? (
      <div className="flex flex-wrap items-center justify-between gap-2">
        <VersionHistoryBar
          versions={versions}
          currentVersion={currentVersion}
          showingDiff={showingDiff}
          compareFrom={compareFrom}
          onSelectVersion={(version) => {
            if (version === latestVersion && pendingUpdate) applyPendingUpdate();
            setViewingVersion(version === latestVersion ? null : version);
            setShowingDiff(false);
          }}
          onToggleDiff={() => setShowingDiff((was) => !was)}
          onChangeCompareFrom={(version) => setCompareFromOverride(version)}
        />
        {isOlder && (
          <span className="text-faint text-ink-3 tabular-nums">
            Viewing v{shown.version} of {latestVersion}
          </span>
        )}
      </div>
    ) : null;
  const diffView = showingDiff ? (
    <VersionDiffView
      fromVersion={compareFrom}
      toVersion={currentVersion}
      diff={diffQuery.data?.diff}
      isLoading={diffQuery.isPending}
      isError={diffQuery.isError}
      onRetry={() => void diffQuery.refetch()}
      onBack={() => setShowingDiff(false)}
    />
  ) : null;
  return (
    <Framed
      key={`${drawing.fileId}/${drawing.version}/${drawing.theme}`}
      drawing={drawing}
      canvas={shown}
      queryFileId={file.id}
      session={session}
      isOlder={isOlder}
      showingDiff={showingDiff}
      versionBar={versionBar}
      diffView={diffView}
      pendingUpdate={pendingUpdate}
      runningRoutineId={runningRoutineId}
      onApplyUpdate={applyPendingUpdate}
      onDismissUpdate={dismissPendingUpdate}
      onRunRoutine={runRoutine}
      onViewRoutine={(routineId) => navigator.go("routines", { id: routineId })}
      onScrollY={onScrollY}
      takeScrollTarget={takeScrollTarget}
      comments={comments}
      onAddComment={(comment) => setComments((prev) => [...prev, comment])}
      onRemoveComment={(id) => setComments((prev) => prev.filter((item) => item.id !== id))}
      onClearComments={() => setComments([])}
    />
  );
}

function routineRunWords(name: string, status: Exclude<RoutineRunStatus, "nothing">): string {
  return {
    started: `Running ${name} now.`,
    running: `${name} is already running.`,
    attached: `${name} will handle this in the run already waiting to start.`,
    off: `${name} is off, so it doesn't run. Turn it on first.`,
    saturated: `Atlas has too much work queued to start ${name} now. Try again in a few minutes.`,
    deduplicated: `${name} already ran for this.`,
  }[status];
}

function Outline({ over = false }: { over?: boolean }) {
  return (
    <div
      role="status"
      aria-label="Opening the Canvas"
      aria-busy="true"
      className={cn(
        "flex flex-col gap-3.5 bg-paper-2 px-sheet py-6",
        over ? "absolute inset-0" : "min-h-[70vh] flex-1",
      )}
    >
      <i className="h-6 w-[46%] rounded-[7px] bg-paper-3" />
      <i className="h-3.5 w-[78%] rounded-[7px] bg-paper-3" />
      <i className="h-3.5 w-[64%] rounded-[7px] bg-paper-3" />
      <i className="mt-4 h-28 rounded-[7px] bg-paper-3" />
      <i className="h-3.5 rounded-[7px] bg-paper-3" />
      <i className="h-3.5 w-[86%] rounded-[7px] bg-paper-3" />
    </div>
  );
}

/** Longer than Chromium's 5 s click activation (kActivationLifespan), which a reply doesn't use. */
const REPLY_EVERY_MS = 6_000;

interface PendingCanvasComment {
  readonly at: string;
  readonly block: string;
  readonly row: number | null;
  readonly text: string;
}

interface PendingRoutineRequest {
  readonly routineId: string;
  readonly label: string;
}

interface PendingActionRequest {
  readonly label: string;
  readonly action: string;
  readonly prompt: string;
  readonly summary?: string;
}

/**
 * Chromium activates a frame's ancestors on a click in it: a reply needs the window's activation.
 */
function Framed({
  drawing,
  canvas,
  queryFileId,
  session,
  isOlder,
  showingDiff,
  versionBar,
  diffView,
  pendingUpdate,
  runningRoutineId,
  onApplyUpdate,
  onDismissUpdate,
  onRunRoutine,
  onViewRoutine,
  onScrollY,
  takeScrollTarget,
  comments,
  onAddComment,
  onRemoveComment,
  onClearComments,
}: {
  drawing: Drawing;
  canvas: CanvasView;
  queryFileId: string;
  session: string | null;
  isOlder: boolean;
  showingDiff: boolean;
  versionBar: ReactNode;
  diffView: ReactNode;
  pendingUpdate: CanvasView | null;
  runningRoutineId: string | null;
  onApplyUpdate: () => void;
  onDismissUpdate: () => void;
  onRunRoutine: (routineId: string, label: string) => void;
  onViewRoutine: (routineId: string) => void;
  onScrollY: (y: number) => void;
  takeScrollTarget: () => number | null;
  comments: readonly QueuedComment[];
  onAddComment: (comment: QueuedComment) => void;
  onRemoveComment: (id: string) => void;
  onClearComments: () => void;
}) {
  const { file_id: fileId } = canvas;
  const filesApi = useFilesApi();
  const queryClient = useQueryClient();
  const host = useCanvasHost();
  const tools = use(PaneTools);
  const frames = useCanvasFrames();
  const slot = useRef<HTMLDivElement>(null);
  const frame = { current: drawing.frame };
  const live = useLiveSources(filesApi, canvas, frame);
  const { linkedRoutines, updatedByRoutine } = canvasRoutineMeta(canvas);
  const primaryRoutine = updatedByRoutine ?? linkedRoutines[0] ?? null;
  const pendingRoutineMeta = pendingUpdate ? canvasRoutineMeta(pendingUpdate) : null;
  const updateRoutineName =
    pendingRoutineMeta?.updatedByRoutine?.name ?? updatedByRoutine?.name ?? null;
  const [pendingFeedback, setPendingFeedback] = useState<CanvasFeedbackRating | null | undefined>(
    undefined,
  );
  const [savingFeedback, setSavingFeedback] = useState(false);
  const feedback = pendingFeedback !== undefined ? pendingFeedback : (canvas.feedback ?? null);
  const rate = (next: CanvasFeedbackRating | null) => {
    if (savingFeedback) return;
    setPendingFeedback(next);
    setSavingFeedback(true);
    filesApi
      .setCanvasFeedback(fileId, next)
      .then((answer) => {
        setPendingFeedback(answer.feedback);
        queryClient.setQueryData<CanvasView | null>(
          canvasQuery(filesApi, queryFileId).queryKey,
          (current) => (current ? { ...current, feedback: answer.feedback } : current),
        );
      })
      .catch(() => setPendingFeedback(undefined))
      .finally(() => setSavingFeedback(false));
  };
  const loaded = useSyncExternalStore(
    (heard) => frames.onLoad(drawing, heard),
    () => frames.loaded(drawing),
  );
  useLayoutEffect(() => {
    const into = slot.current;
    if (into === null) return;
    frames.show(drawing, into);
    return () => frames.hide(drawing);
  }, [frames, drawing]);
  const { tell } = live;
  useEffect(() => {
    const postScrollIfPending = () => {
      const targetY = takeScrollTarget();
      if (targetY !== null) {
        drawing.frame.contentWindow?.postMessage(
          { atlasCanvas: { kind: "scroll_to", y: targetY } },
          "*",
        );
      }
    };
    if (frames.loaded(drawing)) postScrollIfPending();
    return frames.onLoad(drawing, () => {
      tell(drawing.frame.contentWindow);
      postScrollIfPending();
    });
  }, [frames, drawing, tell, takeScrollTarget]);
  const [picking, setPicking] = useState(false);
  const [commentMode, setCommentMode] = useState(false);
  const [pendingComment, setPendingComment] = useState<PendingCanvasComment | null>(null);
  const [pendingLink, setPendingLink] = useState<string | null>(null);
  const [pendingRoutine, setPendingRoutine] = useState<PendingRoutineRequest | null>(null);
  const [pendingAction, setPendingAction] = useState<PendingActionRequest | null>(null);
  const pickingNow = useRef(false);
  const commentModeNow = useRef(false);
  const lastReply = useRef(-Infinity);
  const lastRoutine = useRef(-Infinity);
  const lastAction = useRef(-Infinity);
  useEffect(() => {
    const heard = (event: MessageEvent<unknown>) => {
      if (event.source === null || event.source !== drawing.frame.contentWindow) return;
      const said = frameSaid(event.data);
      if (said === null) return;
      if (said.kind === "scroll") {
        onScrollY(said.y);
        return;
      }
      if (said.kind === "open_link") {
        const clicked =
          navigator.userActivation?.isActive === true && document.activeElement === drawing.frame;
        if (!clicked) return;
        setPendingLink(said.url);
        return;
      }
      if (said.kind === "run_routine") {
        const clicked =
          navigator.userActivation?.isActive === true && document.activeElement === drawing.frame;
        if (!clicked || performance.now() - lastRoutine.current < REPLY_EVERY_MS) return;
        lastRoutine.current = performance.now();
        const linked = linkedRoutines.find((item) => item.id === said.routineId);
        if (linked) {
          onRunRoutine(linked.id, linked.name);
        } else {
          setPendingRoutine({ routineId: said.routineId, label: said.label });
        }
        return;
      }
      if (host === null) return;
      if (said.kind === "propose_action") {
        const clicked =
          navigator.userActivation?.isActive === true && document.activeElement === drawing.frame;
        if (!clicked || performance.now() - lastAction.current < REPLY_EVERY_MS) return;
        lastAction.current = performance.now();
        setPendingAction({
          label: said.label,
          action: said.action,
          prompt: said.prompt,
          ...(said.summary !== undefined ? { summary: said.summary } : {}),
        });
        return;
      }
      if (said.kind === "reply") {
        const clicked =
          navigator.userActivation?.isActive === true && document.activeElement === drawing.frame;
        if (!clicked || performance.now() - lastReply.current < REPLY_EVERY_MS) return;
        lastReply.current = performance.now();
        host.reply(said.text, { fileId, session });
      } else if (said.kind === "selection" && commentModeNow.current && host.applyComments) {
        const { at, block, row, text } = said;
        setPendingComment({ at, block, row, text });
      } else if (said.kind === "selection" && pickingNow.current && host.pick) {
        pickingNow.current = false;
        setPicking(false);
        const { at, block, row, text } = said;
        host.pick({ file_id: fileId, at, block, row, text });
      }
    };
    window.addEventListener("message", heard);
    return () => window.removeEventListener("message", heard);
  }, [host, fileId, drawing, session, linkedRoutines, onRunRoutine, onScrollY]);

  const pick = () => {
    const on = !picking;
    pickingNow.current = on;
    setPicking(on);
    if (on && commentModeNow.current) {
      commentModeNow.current = false;
      setCommentMode(false);
      setPendingComment(null);
    }
    drawing.frame.contentWindow?.postMessage({ atlasCanvas: { kind: "pick", on } }, "*");
  };

  const toggleCommentMode = () => {
    const on = !commentMode;
    commentModeNow.current = on;
    setCommentMode(on);
    if (!on) setPendingComment(null);
    if (on && pickingNow.current) {
      pickingNow.current = false;
      setPicking(false);
    }
    drawing.frame.contentWindow?.postMessage({ atlasCanvas: { kind: "pick", on } }, "*");
  };

  const pendingTargetLabel = pendingComment
    ? pendingComment.row !== null
      ? `${pendingComment.block} · row ${pendingComment.row + 1}`
      : pendingComment.block
    : "";

  const addComment = (note: string) => {
    if (!pendingComment) return;
    const payload: CanvasReviewComment = {
      kind: "canvas",
      file_id: fileId,
      at: pendingComment.at,
      block: pendingComment.block,
      row: pendingComment.row,
      text: pendingComment.text,
      note,
    };
    onAddComment({
      id: crypto.randomUUID(),
      targetLabel: pendingTargetLabel,
      snippet: pendingComment.text,
      note,
      payload,
    });
    setPendingComment(null);
    if (commentModeNow.current) {
      drawing.frame.contentWindow?.postMessage({ atlasCanvas: { kind: "pick", on: true } }, "*");
    }
  };

  const cancelComment = () => {
    setPendingComment(null);
    if (commentModeNow.current) {
      drawing.frame.contentWindow?.postMessage({ atlasCanvas: { kind: "pick", on: true } }, "*");
    }
  };

  const applyComments = () => {
    if (!host?.applyComments || comments.length === 0) return;
    const count = comments.length;
    const summary =
      count === 1
        ? `Apply 1 comment to ${canvas.title}`
        : `Apply ${count} comments to ${canvas.title}`;
    if (
      host.applyComments(
        summary,
        comments.map((item) => item.payload),
      )
    ) {
      onClearComments();
      setPendingComment(null);
      if (commentModeNow.current) {
        commentModeNow.current = false;
        setCommentMode(false);
        drawing.frame.contentWindow?.postMessage({ atlasCanvas: { kind: "pick", on: false } }, "*");
      }
    }
  };

  const canPick = !isOlder && !showingDiff && Boolean(host?.pick);
  const canComment = !isOlder && !showingDiff && Boolean(host?.applyComments);
  const actionButtons =
    canPick || canComment ? (
      <div className="flex items-center gap-1">
        {canPick && (
          <Button type="button" variant="quiet" size="sm" aria-pressed={picking} onClick={pick}>
            Point at a part
          </Button>
        )}
        {canComment && (
          <Button
            type="button"
            variant="quiet"
            size="sm"
            aria-pressed={commentMode}
            onClick={toggleCommentMode}
          >
            Comment
          </Button>
        )}
      </div>
    ) : null;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      {versionBar && <div className={cn(tools && "px-sheet pt-2.5")}>{versionBar}</div>}
      {!showingDiff && pendingUpdate !== null && (
        <div className={cn(tools && "px-sheet pt-2")}>
          <UpdateBanner
            routineName={updateRoutineName}
            onApply={onApplyUpdate}
            onDismiss={onDismissUpdate}
          />
        </div>
      )}
      {!showingDiff && (live.hasSources || primaryRoutine !== null) && (
        <div className={cn("flex flex-col gap-2", tools && "px-sheet pt-1")}>
          {live.hasSources && (
            <LiveBar
              live={live.live}
              consent={live.consent}
              reading={live.reading}
              refresh={live.refresh}
              allowLive={live.allowLive}
            />
          )}
          {primaryRoutine !== null && (
            <RoutineStrip
              routine={primaryRoutine}
              running={runningRoutineId === primaryRoutine.id}
              busy={runningRoutineId !== null}
              onRun={() => onRunRoutine(primaryRoutine.id, primaryRoutine.name)}
              onView={() => onViewRoutine(primaryRoutine.id)}
            />
          )}
        </div>
      )}
      {!showingDiff && runningRoutineId !== null && primaryRoutine === null && (
        <div className={cn(tools && "px-sheet pt-1")}>
          <span role="status" data-working="" className="text-faint text-ink-2">
            Running routine…
          </span>
        </div>
      )}
      {pendingLink !== null && (
        <LinkGuard
          url={pendingLink}
          onCancel={() => setPendingLink(null)}
          onOpen={() => {
            window.atlas.links.open(pendingLink);
            setPendingLink(null);
          }}
        />
      )}
      {pendingRoutine !== null && (
        <RoutineGuard
          routine={pendingRoutine}
          busy={runningRoutineId !== null}
          onCancel={() => setPendingRoutine(null)}
          onRun={() => {
            const target = pendingRoutine;
            setPendingRoutine(null);
            onRunRoutine(target.routineId, target.label);
          }}
        />
      )}
      {pendingAction !== null && host !== null && (
        <ActionGuard
          proposal={pendingAction}
          onCancel={() => setPendingAction(null)}
          onPropose={() => {
            const target = pendingAction;
            setPendingAction(null);
            host.reply(target.prompt, { fileId, session });
          }}
        />
      )}
      {actionButtons && (tools ? createPortal(actionButtons, tools) : actionButtons)}
      {canPick && picking && (
        <span role="status" className={cn("text-faint text-ink-3", tools && "px-sheet pt-2.5")}>
          Click the part to change, then say what to change.
        </span>
      )}
      {canComment && commentMode && pendingComment === null && (
        <span role="status" className={cn("text-faint text-ink-3", tools && "px-sheet pt-2.5")}>
          Click any block on the Canvas to pin a comment.
        </span>
      )}
      {showingDiff && <div className={cn(tools && "px-sheet pb-3")}>{diffView}</div>}
      <div
        ref={slot}
        className={cn(
          "relative flex min-h-0 flex-1 flex-col",
          !loaded && "[&_iframe]:opacity-0",
          showingDiff && "hidden",
        )}
      >
        {!loaded && <Outline over />}
      </div>
      {!showingDiff && !isOlder && pendingComment !== null && (
        <div className={cn(tools && "px-sheet")}>
          <CommentDraftBox
            targetLabel={pendingTargetLabel}
            snippet={pendingComment.text}
            onAdd={addComment}
            onCancel={cancelComment}
          />
        </div>
      )}
      {!showingDiff && !isOlder && comments.length > 0 && (
        <div className={cn(tools && "px-sheet pb-2")}>
          <ReviewCommentsTray
            comments={comments}
            onRemove={onRemoveComment}
            onClear={onClearComments}
            onApply={applyComments}
          />
        </div>
      )}
      {!showingDiff && <FeedbackBar feedback={feedback} saving={savingFeedback} onRate={rate} />}
    </div>
  );
}

const FEEDBACK_OPTIONS = [
  { rating: "good", label: "Good page", icon: "thup" },
  { rating: "bad", label: "Bad page", icon: "thdn" },
] as const;

function FeedbackBar({
  feedback,
  saving,
  onRate,
}: {
  feedback: CanvasFeedbackRating | null;
  saving: boolean;
  onRate: (rating: CanvasFeedbackRating | null) => void;
}) {
  return (
    <div
      role="region"
      aria-label="Page feedback"
      className="flex items-center justify-between gap-2 pt-1 text-faint text-ink-3"
    >
      <span>How was this page?</span>
      <div className="flex items-center gap-1">
        {FEEDBACK_OPTIONS.map((option) => {
          const pressed = feedback === option.rating;
          return (
            <Button
              key={option.rating}
              variant="faint"
              size="sm"
              aria-pressed={pressed}
              disabled={saving}
              onClick={() => onRate(pressed ? null : option.rating)}
            >
              <Icon name={option.icon} size="xs" />
              {option.label}
            </Button>
          );
        })}
      </div>
    </div>
  );
}

function LinkGuard({
  url,
  onCancel,
  onOpen,
}: {
  url: string;
  onCancel: () => void;
  onOpen: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-label="This page wants to open a link"
      className="flex flex-col gap-2 rounded-paper bg-paper-2 p-3.5 shadow-line"
    >
      <p className="m-0 text-body font-medium text-ink">This page wants to open a link</p>
      <p className="m-0 text-meta text-ink-2">
        A link can carry what the page shows. Open it only if you expected this page to send you
        there.
      </p>
      <code className="break-all rounded-inset bg-paper px-2.5 py-1.5 font-mono text-faint text-ink">
        {url}
      </code>
      <div className="flex items-center justify-end gap-2">
        <Button variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button variant="primary" size="sm" onClick={onOpen}>
          Open link
        </Button>
      </div>
    </div>
  );
}

function UpdateBanner({
  routineName,
  onApply,
  onDismiss,
}: {
  routineName: string | null;
  onApply: () => void;
  onDismiss: () => void;
}) {
  return (
    <div
      role="status"
      aria-label="New updates available"
      className="flex flex-wrap items-center justify-between gap-2 rounded-paper bg-paper-2 px-3.5 py-2.5 text-meta text-ink shadow-line"
    >
      <span className="min-w-0 font-medium">
        New updates available
        {routineName ? ` · Updated by ${routineName}` : ""}
      </span>
      <div className="flex items-center gap-1.5">
        <Button type="button" variant="ghost" size="sm" onClick={onDismiss}>
          Dismiss
        </Button>
        <Button type="button" variant="primary" size="sm" onClick={onApply}>
          Apply latest
        </Button>
      </div>
    </div>
  );
}

function RoutineStrip({
  routine,
  running,
  busy,
  onRun,
  onView,
}: {
  routine: CanvasLinkedRoutine;
  running: boolean;
  busy: boolean;
  onRun: () => void;
  onView: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-paper bg-paper px-3 py-1.5 text-faint text-ink-2 shadow-line">
      <span className="flex min-w-0 items-center gap-1.5 truncate">
        <Icon name="repeat" size="xs" className="flex-none text-ink-3" />
        <span className="truncate">Updated by {routine.name}</span>
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          type="button"
          variant="quiet"
          size="sm"
          keepWidth
          disabled={busy}
          aria-busy={running || undefined}
          data-working={running ? "" : undefined}
          onClick={onRun}
        >
          {running ? "Running…" : "Run routine"}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onView}>
          View routine
        </Button>
      </div>
    </div>
  );
}

function RoutineGuard({
  routine,
  busy,
  onCancel,
  onRun,
}: {
  routine: PendingRoutineRequest;
  busy: boolean;
  onCancel: () => void;
  onRun: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-label="This page wants to run a routine"
      className="flex flex-col gap-2 rounded-paper bg-paper-2 p-3.5 shadow-line"
    >
      <p className="m-0 text-body font-medium text-ink">This page wants to run a routine</p>
      <p className="m-0 text-meta text-ink-2">{routine.label}</p>
      <code className="break-all rounded-inset bg-paper px-2.5 py-1.5 font-mono text-faint text-ink">
        {routine.routineId}
      </code>
      <div className="flex items-center justify-end gap-2">
        <Button type="button" variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" variant="primary" size="sm" disabled={busy} onClick={onRun}>
          Run routine
        </Button>
      </div>
    </div>
  );
}

function ActionGuard({
  proposal,
  onCancel,
  onPropose,
}: {
  proposal: PendingActionRequest;
  onCancel: () => void;
  onPropose: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-label="This page wants to propose an action"
      className="flex flex-col gap-2 rounded-paper bg-paper-2 p-3.5 shadow-line"
    >
      <p className="m-0 text-body font-medium text-ink">This page wants to propose an action</p>
      <p className="m-0 text-meta font-medium text-ink-2">
        {proposal.label} · {proposal.action}
      </p>
      {proposal.summary && <p className="m-0 text-meta text-ink-2">{proposal.summary}</p>}
      <p className="m-0 rounded-inset bg-paper px-2.5 py-1.5 text-faint text-ink">
        {proposal.prompt}
      </p>
      <div className="flex items-center justify-end gap-2">
        <Button type="button" variant="quiet" size="sm" onClick={onCancel}>
          Cancel
        </Button>
        <Button type="button" variant="primary" size="sm" onClick={onPropose}>
          Propose in Atlas
        </Button>
      </div>
    </div>
  );
}
