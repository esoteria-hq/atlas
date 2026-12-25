// Background CI & PR watcher store: polls `code_pr.status` per (engine, sessionId),
// compares snapshots with `detectPrTransitions`, and emits deduplicated transition toasts.
import { useStore } from "@nanostores/react";
import { atom, type ReadableAtom } from "nanostores";
import type { CodePrState, CodePrStatusKind, CodePrStatusResult } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "../api/engine-context";
import { toast } from "../components/toast";
import { type Cancel, every } from "../lib/timers";

export const DEFAULT_PR_WATCH_INTERVAL_MS = 30_000;

type PrCheckOverall = "pass" | "fail" | "pending" | "none";

interface PrWatchSnapshot {
  prNumber: number;
  state: CodePrState;
  checkOverall: PrCheckOverall;
  totalChecks: number;
  passCount: number;
  failCount: number;
  pendingCount: number;
  failingCheckNames: readonly string[];
  unresolvedCount: number;
}

interface WatchedPrState {
  watching: boolean;
  lastCheckedAt: number | null;
  lastSnapshot: PrWatchSnapshot | null;
  statusLine: string;
}

type PrTransitionKind = "ci_passed" | "ci_failed" | "review_comment" | "merged";

interface PrTransition {
  kind: PrTransitionKind;
  message: string;
}

interface StartWatchingPrOptions {
  /** Poll cadence in ms; defaults to 30_000. */
  intervalMs?: number;
  /** Optional already-loaded PR status used to seed the baseline without an immediate RPC. */
  initialStatus?: CodePrStatusResult | null;
  /** Optional notification sink; defaults to `toast`. */
  notify?: (message: string) => void;
  /** Optional clock for `lastCheckedAt`; defaults to `Date.now`. */
  now?: () => number;
  /** Optional hook called after each successful poll with raw status and transition flag. */
  onStatusUpdate?: (result: CodePrStatusResult, transitioned: boolean) => void;
}

const IDLE_WATCH_STATE: WatchedPrState = {
  watching: false,
  lastCheckedAt: null,
  lastSnapshot: null,
  statusLine: "",
};

const TERMINAL_STATUSES: ReadonlySet<CodePrStatusKind> = new Set([
  "no_pr",
  "not_git_repo",
  "gh_missing",
  "gh_auth_required",
]);

const MAX_FAILURE_NAMES = 3;

interface WatchHandle {
  token: number;
  inFlight: boolean;
  cancelTimer: Cancel | null;
}

interface PrWatcherManager {
  readonly $watched: ReadableAtom<ReadonlyMap<string, WatchedPrState>>;
  setEntry(sessionId: string, state: WatchedPrState): void;
  getEntry(sessionId: string): WatchedPrState;
  readonly handles: Map<string, WatchHandle>;
  nextToken: number;
}

const managers = new WeakMap<EngineClient, PrWatcherManager>();

function getManager(engine: EngineClient): PrWatcherManager {
  const existing = managers.get(engine);
  if (existing) return existing;
  const $store = atom<ReadonlyMap<string, WatchedPrState>>(new Map());
  const manager: PrWatcherManager = {
    $watched: $store,
    setEntry(sessionId, state) {
      const next = new Map($store.get());
      next.set(sessionId, state);
      $store.set(next);
    },
    getEntry(sessionId) {
      return $store.get().get(sessionId) ?? IDLE_WATCH_STATE;
    },
    handles: new Map(),
    nextToken: 1,
  };
  managers.set(engine, manager);
  return manager;
}

/** Read-only nanostore of watched PR sessions isolated to `engine`. */
function getPrWatcherStore(
  engine: EngineClient,
): ReadableAtom<ReadonlyMap<string, WatchedPrState>> {
  return getManager(engine).$watched;
}

/** Read the current watch state for one session on `engine`. */
export function getWatchedPrState(engine: EngineClient, sessionId: string): WatchedPrState {
  return getManager(engine).getEntry(sessionId);
}

/** React hook returning the live `WatchedPrState` for `sessionId` on the active engine. */
export function useWatchedPrState(sessionId: string): WatchedPrState {
  const engine = useEngine();
  const watched = useStore(getPrWatcherStore(engine));
  return watched.get(sessionId) ?? IDLE_WATCH_STATE;
}

/** Normalize a `code_pr.status` response into a compact, deterministic snapshot. */
export function snapshotFromPrStatus(result: CodePrStatusResult): PrWatchSnapshot | null {
  if (result.status !== "ok" || !result.pr) return null;
  let passCount = 0;
  let failCount = 0;
  let pendingCount = 0;
  const failingNames = new Set<string>();
  for (const check of result.checks) {
    if (check.state === "pass") passCount += 1;
    else if (check.state === "fail") {
      failCount += 1;
      if (check.name) failingNames.add(check.name);
    } else if (check.state === "pending") pendingCount += 1;
  }
  const checkOverall = overallCheckBucket(result.checks.length, passCount, failCount, pendingCount);
  const unresolvedCount = result.threads.filter((thread) => !thread.is_resolved).length;
  return {
    prNumber: result.pr.number,
    state: result.pr.state,
    checkOverall,
    totalChecks: result.checks.length,
    passCount,
    failCount,
    pendingCount,
    failingCheckNames: [...failingNames].sort(),
    unresolvedCount,
  };
}

function overallCheckBucket(
  total: number,
  passCount: number,
  failCount: number,
  pendingCount: number,
): PrCheckOverall {
  if (total === 0) return "none";
  if (failCount > 0) return "fail";
  if (pendingCount > 0) return "pending";
  return passCount > 0 ? "pass" : "none";
}

const SCALAR_SNAPSHOT_KEYS = [
  "prNumber",
  "state",
  "checkOverall",
  "totalChecks",
  "passCount",
  "failCount",
  "pendingCount",
  "unresolvedCount",
] as const;

/** Structural equality check so identical snapshots never trigger redundant updates or toasts. */
export function snapshotsEqual(a: PrWatchSnapshot | null, b: PrWatchSnapshot | null): boolean {
  if (a === b) return true;
  if (!a || !b) return false;
  if (SCALAR_SNAPSHOT_KEYS.some((key) => a[key] !== b[key])) return false;
  if (a.failingCheckNames.length !== b.failingCheckNames.length) return false;
  return a.failingCheckNames.every((name, idx) => name === b.failingCheckNames[idx]);
}

function formatFailureNames(names: readonly string[]): string {
  if (names.length === 0) return "checks";
  if (names.length <= MAX_FAILURE_NAMES) return names.join(", ");
  const shown = names.slice(0, MAX_FAILURE_NAMES).join(", ");
  return `${shown}, +${names.length - MAX_FAILURE_NAMES} more`;
}

function detectMergeTransition(prev: PrWatchSnapshot, next: PrWatchSnapshot): PrTransition | null {
  if (prev.state === "merged" || next.state !== "merged") return null;
  return { kind: "merged", message: `PR #${next.prNumber} merged.` };
}

function detectCiPassTransition(prev: PrWatchSnapshot, next: PrWatchSnapshot): PrTransition | null {
  if (prev.checkOverall === "pass" || next.checkOverall !== "pass" || next.passCount < 1) {
    return null;
  }
  return {
    kind: "ci_passed",
    message: `PR #${next.prNumber}: all ${next.passCount} CI checks passed.`,
  };
}

function detectReviewTransition(prev: PrWatchSnapshot, next: PrWatchSnapshot): PrTransition | null {
  const delta = next.unresolvedCount - prev.unresolvedCount;
  if (delta <= 0) return null;
  const noun = delta === 1 ? "comment" : "comments";
  return {
    kind: "review_comment",
    message: `PR #${next.prNumber}: ${delta} new review ${noun}.`,
  };
}

/** Pure transition detector comparing two snapshots of the same pull request. */
export function detectPrTransitions(
  prev: PrWatchSnapshot | null,
  next: PrWatchSnapshot | null,
): PrTransition[] {
  if (!prev || !next || prev.prNumber !== next.prNumber || snapshotsEqual(prev, next)) {
    return [];
  }
  const candidates = [
    detectMergeTransition(prev, next),
    detectCiPassTransition(prev, next),
    detectFailureTransition(prev, next),
    detectReviewTransition(prev, next),
  ];
  return candidates.filter((item): item is PrTransition => item !== null);
}

function detectFailureTransition(
  prev: PrWatchSnapshot,
  next: PrWatchSnapshot,
): PrTransition | null {
  const prevFailed = new Set(prev.failingCheckNames);
  const added = next.failingCheckNames.filter((name) => !prevFailed.has(name));
  if (added.length === 0 && next.failCount <= prev.failCount) return null;
  const names = added.length > 0 ? added : next.failingCheckNames;
  return {
    kind: "ci_failed",
    message: `PR #${next.prNumber}: CI failed (${formatFailureNames(names)}).`,
  };
}

function watchingStatusLine(snapshot: PrWatchSnapshot | null): string {
  if (!snapshot) return "Watching PR";
  if (snapshot.failCount > 0) return `Watching · ${snapshot.failCount} failed`;
  if (snapshot.pendingCount > 0) return `Watching · ${snapshot.pendingCount} pending`;
  if (snapshot.passCount > 0) return `Watching · ${snapshot.passCount} passed`;
  return "Watching · no checks";
}

function isTerminalResult(result: CodePrStatusResult, snapshot: PrWatchSnapshot | null): boolean {
  if (TERMINAL_STATUSES.has(result.status)) return true;
  if (result.status === "ok" && !snapshot) return true;
  return snapshot?.state === "merged" || snapshot?.state === "closed";
}

function terminalStatusLine(snapshot: PrWatchSnapshot | null): string {
  if (snapshot?.state === "merged") return `PR #${snapshot.prNumber} merged`;
  if (snapshot?.state === "closed") return `PR #${snapshot.prNumber} closed`;
  return "Watcher stopped";
}

function clearHandle(manager: PrWatcherManager, sessionId: string): void {
  const existing = manager.handles.get(sessionId);
  if (!existing) return;
  existing.cancelTimer?.();
  existing.cancelTimer = null;
  manager.handles.delete(sessionId);
}

interface PollContext {
  engine: EngineClient;
  manager: PrWatcherManager;
  sessionId: string;
  token: number;
  notify: (message: string) => void;
  now: () => number;
  onStatusUpdate?: (result: CodePrStatusResult, transitioned: boolean) => void;
}

async function runPoll(ctx: PollContext): Promise<void> {
  const active = ctx.manager.handles.get(ctx.sessionId);
  if (!active || active.token !== ctx.token || active.inFlight) return;
  active.inFlight = true;
  try {
    const result = await ctx.engine.request("code_pr.status", {
      session_id: ctx.sessionId,
      include_logs: false,
    });
    if (ctx.manager.handles.get(ctx.sessionId)?.token !== ctx.token) return;
    applyPollResult(ctx.manager, ctx.sessionId, result, ctx.notify, ctx.now, ctx.onStatusUpdate);
  } catch {
    if (ctx.manager.handles.get(ctx.sessionId)?.token !== ctx.token) return;
    const prior = ctx.manager.getEntry(ctx.sessionId);
    ctx.manager.setEntry(ctx.sessionId, {
      ...prior,
      watching: true,
      statusLine: "Retrying on next check",
    });
  } finally {
    active.inFlight = false;
  }
}

/** Start background polling for `sessionId` on `engine`, emitting transition toasts. */
export function startWatchingPr(
  engine: EngineClient,
  sessionId: string,
  options: StartWatchingPrOptions = {},
): () => void {
  const manager = getManager(engine);
  clearHandle(manager, sessionId);

  const intervalMs = Math.max(50, options.intervalMs ?? DEFAULT_PR_WATCH_INTERVAL_MS);
  const notify = options.notify ?? ((message: string) => void toast(message));
  const now = options.now ?? (() => Date.now());
  const seed = options.initialStatus ? snapshotFromPrStatus(options.initialStatus) : null;

  if (options.initialStatus && isTerminalResult(options.initialStatus, seed)) {
    manager.setEntry(sessionId, {
      watching: false,
      lastCheckedAt: now(),
      lastSnapshot: seed,
      statusLine: terminalStatusLine(seed),
    });
    return () => stopWatchingPr(engine, sessionId);
  }

  const token = manager.nextToken++;
  const handle: WatchHandle = { token, inFlight: false, cancelTimer: null };
  manager.handles.set(sessionId, handle);
  manager.setEntry(sessionId, {
    watching: true,
    lastCheckedAt: seed ? now() : null,
    lastSnapshot: seed,
    statusLine: watchingStatusLine(seed),
  });

  const pollContext: PollContext = {
    engine,
    manager,
    sessionId,
    token,
    notify,
    now,
    ...(options.onStatusUpdate ? { onStatusUpdate: options.onStatusUpdate } : {}),
  };

  handle.cancelTimer = every(intervalMs, () => {
    void runPoll(pollContext);
  });

  if (!seed) {
    void runPoll(pollContext);
  }

  return () => stopWatchingPr(engine, sessionId);
}

function applyPollResult(
  manager: PrWatcherManager,
  sessionId: string,
  result: CodePrStatusResult,
  notify: (message: string) => void,
  now: () => number,
  onStatusUpdate?: (result: CodePrStatusResult, transitioned: boolean) => void,
): void {
  const prevEntry = manager.getEntry(sessionId);
  const nextSnapshot = snapshotFromPrStatus(result);
  const transitions = detectPrTransitions(prevEntry.lastSnapshot, nextSnapshot);
  for (const transition of transitions) notify(transition.message);

  const checkedAt = now();
  if (isTerminalResult(result, nextSnapshot)) {
    clearHandle(manager, sessionId);
    manager.setEntry(sessionId, {
      watching: false,
      lastCheckedAt: checkedAt,
      lastSnapshot: nextSnapshot ?? prevEntry.lastSnapshot,
      statusLine: terminalStatusLine(nextSnapshot),
    });
    onStatusUpdate?.(result, transitions.length > 0 || nextSnapshot !== prevEntry.lastSnapshot);
    return;
  }

  const unchanged = snapshotsEqual(prevEntry.lastSnapshot, nextSnapshot);
  manager.setEntry(sessionId, {
    watching: true,
    lastCheckedAt: checkedAt,
    lastSnapshot: unchanged ? prevEntry.lastSnapshot : nextSnapshot,
    statusLine: watchingStatusLine(nextSnapshot),
  });
  onStatusUpdate?.(result, transitions.length > 0);
}

/** Stop background watching for a single session on `engine`. */
export function stopWatchingPr(engine: EngineClient, sessionId: string): void {
  const manager = managers.get(engine);
  if (!manager) return;
  clearHandle(manager, sessionId);
  const prev = manager.getEntry(sessionId);
  if (!prev.watching && prev.statusLine === "") return;
  manager.setEntry(sessionId, {
    ...prev,
    watching: false,
    statusLine: "",
  });
}

/** Stop every active PR watcher on `engine` and clear all timers. */
export function stopAllPrWatches(engine: EngineClient): void {
  const manager = managers.get(engine);
  if (!manager) return;
  const sessionIds = [...manager.handles.keys()];
  for (const sessionId of sessionIds) {
    clearHandle(manager, sessionId);
  }
  const current = manager.$watched.get();
  if (current.size === 0) return;
  for (const [sessionId, entry] of current.entries()) {
    if (entry.watching || entry.statusLine !== "") {
      manager.setEntry(sessionId, { ...entry, watching: false, statusLine: "" });
    }
  }
}
