// Server-authoritative cross-device sync store: read cursors, pinned chats, pinned Library items,
// unread conversation count for the Dock badge, and stuck-routine reconnect alert channel.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useRef } from "react";
import type { EngineClient } from "../../shared/engine-client";
import {
  fetchSyncState,
  markSyncRead,
  onSyncChanged,
  type ReconnectAlertChannel,
  setSyncPin,
  setSyncReconnectAlerts,
  type SyncState,
} from "../api/sync";
import { $pinnedChats, clearPinnedChats, setPinnedChats, togglePinnedChat } from "./pinned-chats";
import {
  clearOpenedUnreadMark,
  loadSeen,
  type OpenedUnreadMark,
  saveSeen,
  type Seen,
  setOpenedUnreadMark,
} from "./seen";

const EMPTY_SYNC_STATE: SyncState = {
  seen_baseline: null,
  seen_cursors: {},
  pinned_sessions: [],
  pinned_library: [],
  reconnect_alert_channel: "none",
  reconnect_alert_target: null,
};

export const $syncState = atom<SyncState>(EMPTY_SYNC_STATE);
const $remoteSeen = atom<Seen>({ since: null, at: {} });
export const $unreadConversationCount = atom<number>(0);
export const $pinnedLibrary = atom<readonly string[]>([]);

let cachedDeviceId: string | null = null;
let connectedEngine: EngineClient | null = null;
let mutationVersion = 0;
let inFlightMutations = 0;

async function currentDeviceId(): Promise<string | null> {
  if (cachedDeviceId) return cachedDeviceId;
  try {
    const id = await window.atlas?.alerts?.deviceId();
    if (typeof id === "string" && id.length > 0) {
      cachedDeviceId = id;
      return id;
    }
  } catch {
    // Device id is optional echo-suppression metadata.
  }
  return null;
}

/** Monotonic merge of local and server read cursors so read state never moves backwards and
 * remote reads immediately clear unread indicators. */
export function mergeSeen(local: Seen, server: SyncState): Seen {
  const since =
    local.since !== null && server.seen_baseline !== null
      ? Math.max(local.since, server.seen_baseline)
      : (local.since ?? server.seen_baseline);
  let changed = since !== local.since;
  const at: Record<string, number> = { ...local.at };
  for (const [sessionId, serverTime] of Object.entries(server.seen_cursors)) {
    if (typeof serverTime !== "number" || !Number.isFinite(serverTime)) continue;
    const prev = at[sessionId];
    const next = prev === undefined ? serverTime : Math.max(prev, serverTime);
    if (next !== prev) {
      at[sessionId] = next;
      changed = true;
    }
  }
  return changed ? { since, at } : local;
}

function mergeCursors(
  current: SyncState,
  incoming: SyncState,
): Pick<SyncState, "seen_baseline" | "seen_cursors"> {
  const merged = mergeSeen({ since: current.seen_baseline, at: current.seen_cursors }, incoming);
  return {
    seen_baseline: merged.since,
    seen_cursors: { ...merged.at },
  };
}

function arraysEqual(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((item, index) => item === b[index]);
}

function cursorsEqual(
  a: Readonly<Record<string, number>>,
  b: Readonly<Record<string, number>>,
): boolean {
  const aKeys = Object.keys(a);
  const bKeys = Object.keys(b);
  return aKeys.length === bKeys.length && aKeys.every((key) => a[key] === b[key]);
}

function syncStateEqual(a: SyncState, b: SyncState): boolean {
  return (
    a.seen_baseline === b.seen_baseline &&
    a.reconnect_alert_channel === b.reconnect_alert_channel &&
    a.reconnect_alert_target === b.reconnect_alert_target &&
    arraysEqual(a.pinned_sessions, b.pinned_sessions) &&
    arraysEqual(a.pinned_library, b.pinned_library) &&
    cursorsEqual(a.seen_cursors, b.seen_cursors)
  );
}

function applyServerSyncState(server: SyncState): void {
  const local = loadSeen();
  const mergedLocal = mergeSeen(local, server);
  if (mergedLocal !== local) {
    saveSeen(mergedLocal);
    $remoteSeen.set(mergedLocal);
  }

  const current = $syncState.get();
  const cursors = mergeCursors(current, {
    ...server,
    seen_baseline: mergedLocal.since,
    seen_cursors: { ...mergedLocal.at },
  });
  const next: SyncState = {
    seen_baseline: cursors.seen_baseline,
    seen_cursors: cursors.seen_cursors,
    pinned_sessions: [...server.pinned_sessions],
    pinned_library: [...server.pinned_library],
    reconnect_alert_channel: server.reconnect_alert_channel,
    reconnect_alert_target: server.reconnect_alert_target,
  };
  if (!syncStateEqual(current, next)) $syncState.set(next);
  if (!arraysEqual($pinnedChats.get(), next.pinned_sessions)) setPinnedChats(next.pinned_sessions);
  if (!arraysEqual($pinnedLibrary.get(), next.pinned_library))
    $pinnedLibrary.set(next.pinned_library);
}

/** Connect `$syncState` to the engine: pulls `sync.state` on open/reconnect and listens for
 * `sync.changed` profile events. Returns the cleanup function. */
export function connectSync(engine: EngineClient): () => void {
  let stopped = false;
  connectedEngine = engine;
  const pull = () => {
    if (stopped || engine.state !== "open") return;
    void fetchSyncState(engine)
      .then((state) => {
        if (!stopped && state && inFlightMutations === 0) applyServerSyncState(state);
      })
      .catch(() => undefined);
  };
  const offChanged = onSyncChanged(engine, ({ state, source_device_id }) => {
    if (stopped) return;
    if (
      source_device_id &&
      cachedDeviceId &&
      source_device_id === cachedDeviceId &&
      inFlightMutations > 0
    )
      return;
    applyServerSyncState(state);
  });
  const offState = engine.onState((state) => {
    if (state === "open") pull();
  });
  if (engine.state === "open") pull();
  return () => {
    stopped = true;
    if (connectedEngine === engine) connectedEngine = null;
    offChanged();
    offState();
  };
}

export function useSyncConnection(engine: EngineClient): void {
  useEffect(() => connectSync(engine), [engine]);
}

export function useSyncState(): SyncState {
  return useStore($syncState);
}

/** Reactive read-cursor state updated only when remote sync advances beyond local state. */
export function useRemoteSeen(): Seen {
  return useStore($remoteSeen);
}

export function usePinnedLibrary(): readonly string[] {
  return useStore($pinnedLibrary);
}

/** Publishes the current open session's read cursor to the engine whenever it advances. */
export function useSyncActiveRead(
  engine: EngineClient | null,
  sessionId: string | null,
  seenAt: number | null,
  baseline: number | null,
): void {
  const lastSyncedRef = useRef<{
    sessionId: string;
    seenAt: number;
    baseline: number | null;
  } | null>(null);
  useEffect(() => {
    if (!sessionId || seenAt === null) return;
    const serverAt = $syncState.get().seen_cursors[sessionId];
    const prev = lastSyncedRef.current;
    if (prev?.sessionId === sessionId && prev.seenAt >= seenAt && prev.baseline === baseline)
      return;
    if (serverAt !== undefined && serverAt >= seenAt) {
      lastSyncedRef.current = { sessionId, seenAt, baseline };
      return;
    }
    lastSyncedRef.current = { sessionId, seenAt, baseline };
    void syncMarkSessionRead(engine, sessionId, seenAt, baseline);
  }, [engine, sessionId, seenAt, baseline]);
}

/** Keeps `$unreadConversationCount` in sync with the Rail's unread conversation count. */
export function usePublishUnreadConversations(count: number): void {
  useEffect(() => {
    if ($unreadConversationCount.get() !== count) $unreadConversationCount.set(count);
  }, [count]);
  useEffect(() => () => $unreadConversationCount.set(0), []);
}

/** Publishes the opened session's prior read watermark for the "New messages" divider. */
export function usePublishOpenedUnreadMark(mark: OpenedUnreadMark | null): void {
  useEffect(() => {
    setOpenedUnreadMark(mark);
  }, [mark]);
  useEffect(() => () => setOpenedUnreadMark(null), []);
}

export async function syncMarkSessionRead(
  engine: EngineClient | null,
  sessionId: string,
  seenAt: number,
  baseline: number | null,
): Promise<void> {
  const current = $syncState.get();
  const prevAt = current.seen_cursors[sessionId];
  const nextAt = prevAt === undefined ? seenAt : Math.max(prevAt, seenAt);
  const nextBaseline =
    current.seen_baseline !== null && baseline !== null
      ? Math.max(current.seen_baseline, baseline)
      : (current.seen_baseline ?? baseline);
  if (nextAt !== prevAt || nextBaseline !== current.seen_baseline) {
    $syncState.set({
      ...current,
      seen_baseline: nextBaseline,
      seen_cursors: { ...current.seen_cursors, [sessionId]: nextAt },
    });
  }
  if (!engine || engine.state !== "open") return;
  const deviceId = await currentDeviceId();
  try {
    const server = await markSyncRead(engine, {
      session_id: sessionId,
      seen_at: nextAt,
      baseline: nextBaseline,
      device_id: deviceId,
    });
    if (server && inFlightMutations === 0) applyServerSyncState(server);
  } catch {
    // Keep optimistic local read cursors when the engine socket is unavailable.
  }
}

/** Stable module-level handler for toggling a pinned chat via the active sync engine. */
export function togglePinnedChatSynced(sessionId: string): void {
  void syncTogglePinnedChat(connectedEngine, sessionId);
}

/** Monotonic merge of local `Seen` with remote `Seen` without allocating when unchanged. */
export function mergeRemoteSeen(local: Seen, remote: Seen): Seen {
  if (remote.since === null && Object.keys(remote.at).length === 0) return local;
  return mergeSeen(local, {
    seen_baseline: remote.since,
    seen_cursors: remote.at,
    pinned_sessions: [],
    pinned_library: [],
    reconnect_alert_channel: "none",
    reconnect_alert_target: null,
  });
}

async function syncTogglePinnedChat(engine: EngineClient | null, sessionId: string): Promise<void> {
  const wasPinned = $pinnedChats.get().includes(sessionId);
  const nextPinned = !wasPinned;
  togglePinnedChat(sessionId);
  const pinnedSessions = [...$pinnedChats.get()];
  $syncState.set({ ...$syncState.get(), pinned_sessions: pinnedSessions });

  if (!engine || engine.state !== "open") return;
  const version = ++mutationVersion;
  inFlightMutations += 1;
  try {
    const deviceId = await currentDeviceId();
    const server = await setSyncPin(engine, {
      kind: "session",
      item_id: sessionId,
      pinned: nextPinned,
      device_id: deviceId,
    });
    if (server && version === mutationVersion) applyServerSyncState(server);
  } catch {
    // Optimistic local pin remains intact when the engine cannot sync.
  } finally {
    inFlightMutations = Math.max(0, inFlightMutations - 1);
  }
}

/** Pins an item under the first of its ids, or takes off every pin it has. */
export async function togglePinnedIds(
  engine: EngineClient | null,
  ids: readonly string[],
): Promise<void> {
  const pinned = $pinnedLibrary.get().filter((id) => ids.includes(id));
  for (const id of pinned.length ? pinned : ids.slice(0, 1))
    await syncTogglePinnedLibrary(engine, id);
}

async function syncTogglePinnedLibrary(engine: EngineClient | null, itemId: string): Promise<void> {
  const current = $pinnedLibrary.get();
  const nextPinned = !current.includes(itemId);
  const next = nextPinned ? [itemId, ...current] : current.filter((each) => each !== itemId);
  $pinnedLibrary.set(next);
  $syncState.set({ ...$syncState.get(), pinned_library: next });

  if (!engine || engine.state !== "open") return;
  const version = ++mutationVersion;
  inFlightMutations += 1;
  try {
    const deviceId = await currentDeviceId();
    const server = await setSyncPin(engine, {
      kind: "library",
      item_id: itemId,
      pinned: nextPinned,
      device_id: deviceId,
    });
    if (server && version === mutationVersion) applyServerSyncState(server);
  } catch {
    // Optimistic local pin remains intact when the engine cannot sync.
  } finally {
    inFlightMutations = Math.max(0, inFlightMutations - 1);
  }
}

export async function syncSetReconnectAlerts(
  engine: EngineClient | null,
  channel: ReconnectAlertChannel,
  target: string | null = null,
): Promise<void> {
  $syncState.set({
    ...$syncState.get(),
    reconnect_alert_channel: channel,
    reconnect_alert_target: target,
  });

  if (!engine || engine.state !== "open") return;
  const version = ++mutationVersion;
  inFlightMutations += 1;
  try {
    const deviceId = await currentDeviceId();
    const server = await setSyncReconnectAlerts(engine, {
      channel,
      target,
      device_id: deviceId,
    });
    if (server && version === mutationVersion) applyServerSyncState(server);
  } catch {
    // Optimistic local choice remains intact when the engine cannot sync.
  } finally {
    inFlightMutations = Math.max(0, inFlightMutations - 1);
  }
}

export function resetSyncState(): void {
  cachedDeviceId = null;
  connectedEngine = null;
  mutationVersion = 0;
  inFlightMutations = 0;
  $syncState.set(EMPTY_SYNC_STATE);
  $remoteSeen.set({ since: null, at: {} });
  $unreadConversationCount.set(0);
  $pinnedLibrary.set([]);
  clearOpenedUnreadMark();
  clearPinnedChats();
}
