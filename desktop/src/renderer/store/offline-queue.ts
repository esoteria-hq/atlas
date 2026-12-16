// Per-session FIFO offline send queue, keyed by idempotent retryKey (clientNonce).
// Persists text-only entries in localStorage while keeping File references in memory.
import type {
  AttachedCard,
  CanvasSelection,
  OnScreen,
  ReviewComment,
} from "../../contract/generated";
import { isRecord, isString } from "../../shared/narrow";
import type { MessageFile } from "./chat-files";

const STORAGE_KEY = "atlas.offline-queue";
const NEW_SESSION = "__new__";

export interface QueueStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export interface QueuedMessage {
  localId: string;
  retryKey: string;
  sessionId: string | null;
  text: string;
  files: MessageFile[];
  rawFiles: File[];
  card: AttachedCard | null;
  onScreen?: OnScreen | undefined;
  selection?: CanvasSelection | undefined;
  reviewComments?: ReviewComment[] | undefined;
  queuedAt: number;
}

type EnqueueInput = Omit<QueuedMessage, "queuedAt"> & { queuedAt?: number | undefined };

interface PersistedEntry {
  localId: string;
  retryKey: string;
  sessionId: string | null;
  text: string;
  queuedAt: number;
}

export interface OfflineQueue {
  enqueue(entry: EnqueueInput): QueuedMessage;
  list(sessionId: string | null): readonly QueuedMessage[];
  peek(sessionId: string | null): QueuedMessage | undefined;
  getByLocalId(localId: string): QueuedMessage | undefined;
  removeByRetryKey(retryKey: string): QueuedMessage | undefined;
  removeByLocalId(localId: string): QueuedMessage | undefined;
  retarget(fromSessionId: string | null, toSessionId: string): void;
  size(sessionId?: string | null): number;
  clear(): void;
}

const BROWSER_STORAGE: QueueStorage = {
  getItem: () => (typeof localStorage === "undefined" ? null : localStorage.getItem(STORAGE_KEY)),
  setItem: (_key, value) => {
    if (typeof localStorage !== "undefined") localStorage.setItem(STORAGE_KEY, value);
  },
  removeItem: () => {
    if (typeof localStorage !== "undefined") localStorage.removeItem(STORAGE_KEY);
  },
};

export function forgetOfflineQueue(): void {
  try {
    if (typeof localStorage !== "undefined") localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage may be unavailable or locked down.
  }
}

function parsePersistedEntry(raw: unknown): PersistedEntry | null {
  if (!isRecord(raw)) return null;
  if (!isString(raw.localId) || !isString(raw.retryKey) || !isString(raw.text)) return null;
  const sessionId =
    raw.sessionId === null ? null : isString(raw.sessionId) ? raw.sessionId : undefined;
  if (sessionId === undefined) return null;
  if (typeof raw.queuedAt !== "number" || !Number.isFinite(raw.queuedAt)) return null;
  return {
    localId: raw.localId,
    retryKey: raw.retryKey,
    sessionId,
    text: raw.text,
    queuedAt: raw.queuedAt,
  };
}

function loadEntries(storage: QueueStorage | null): QueuedMessage[] {
  if (!storage) return [];
  let raw: string | null;
  try {
    raw = storage.getItem(STORAGE_KEY);
  } catch {
    return [];
  }
  if (!raw) return [];
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  const loaded: QueuedMessage[] = [];
  const seen = new Set<string>();
  for (const item of parsed) {
    const entry = parsePersistedEntry(item);
    if (!entry || seen.has(entry.retryKey)) continue;
    seen.add(entry.retryKey);
    loaded.push({
      ...entry,
      files: [],
      rawFiles: [],
      card: null,
    });
  }
  return loaded;
}

function saveEntries(storage: QueueStorage | null, queues: Map<string, QueuedMessage[]>): void {
  if (!storage) return;
  const persisted: PersistedEntry[] = [];
  for (const entries of queues.values()) {
    for (const entry of entries) {
      if (!entry.text.trim()) continue;
      persisted.push({
        localId: entry.localId,
        retryKey: entry.retryKey,
        sessionId: entry.sessionId,
        text: entry.text,
        queuedAt: entry.queuedAt,
      });
    }
  }
  try {
    if (persisted.length === 0) storage.removeItem(STORAGE_KEY);
    else storage.setItem(STORAGE_KEY, JSON.stringify(persisted));
  } catch {
    return;
  }
}

const bucketKey = (sessionId: string | null): string => sessionId ?? NEW_SESSION;

export function createOfflineQueue(options?: { storage?: QueueStorage | null }): OfflineQueue {
  const storage = options && "storage" in options ? (options.storage ?? null) : BROWSER_STORAGE;
  const queues = new Map<string, QueuedMessage[]>();
  const byRetryKey = new Map<string, QueuedMessage>();
  const byLocalId = new Map<string, QueuedMessage>();

  const insert = (entry: QueuedMessage) => {
    const key = bucketKey(entry.sessionId);
    const list = queues.get(key) ?? [];
    list.push(entry);
    queues.set(key, list);
    byRetryKey.set(entry.retryKey, entry);
    byLocalId.set(entry.localId, entry);
  };

  for (const entry of loadEntries(storage)) insert(entry);

  const persist = () => saveEntries(storage, queues);

  const removeEntry = (target: QueuedMessage | undefined): QueuedMessage | undefined => {
    if (!target) return undefined;
    const key = bucketKey(target.sessionId);
    const list = queues.get(key);
    if (list) {
      const next = list.filter((item) => item.retryKey !== target.retryKey);
      if (next.length === 0) queues.delete(key);
      else queues.set(key, next);
    }
    byRetryKey.delete(target.retryKey);
    byLocalId.delete(target.localId);
    persist();
    return target;
  };

  return {
    enqueue(input) {
      const existing = byRetryKey.get(input.retryKey);
      if (existing) return existing;
      const entry: QueuedMessage = {
        ...input,
        queuedAt: input.queuedAt ?? Date.now(),
      };
      insert(entry);
      persist();
      return entry;
    },
    list(sessionId) {
      return [...(queues.get(bucketKey(sessionId)) ?? [])];
    },
    peek(sessionId) {
      return queues.get(bucketKey(sessionId))?.[0];
    },
    getByLocalId(localId) {
      return byLocalId.get(localId);
    },
    removeByRetryKey(retryKey) {
      return removeEntry(byRetryKey.get(retryKey));
    },
    removeByLocalId(localId) {
      return removeEntry(byLocalId.get(localId));
    },
    retarget(fromSessionId, toSessionId) {
      const fromKey = bucketKey(fromSessionId);
      const toKey = bucketKey(toSessionId);
      if (fromKey === toKey) return;
      const moving = queues.get(fromKey);
      if (!moving || moving.length === 0) return;
      queues.delete(fromKey);
      const dest = queues.get(toKey) ?? [];
      for (const entry of moving) {
        const updated: QueuedMessage = { ...entry, sessionId: toSessionId };
        dest.push(updated);
        byRetryKey.set(updated.retryKey, updated);
        byLocalId.set(updated.localId, updated);
      }
      queues.set(toKey, dest);
      persist();
    },
    size(sessionId) {
      if (sessionId !== undefined) return queues.get(bucketKey(sessionId))?.length ?? 0;
      return byRetryKey.size;
    },
    clear() {
      queues.clear();
      byRetryKey.clear();
      byLocalId.clear();
      persist();
    },
  };
}
