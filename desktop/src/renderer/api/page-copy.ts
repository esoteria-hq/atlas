// The page copy (GLOSSARY.md): what each page last showed, kept on this computer so the next window
// opens every page with it at once and reads it again quietly behind it. Only reads made `kept` are
// copied; a copy belongs to one sign-in, each read in it to the shape it was written in (an app
// update keeps every read whose shape it left as it was), it lasts a week, and sign-out forgets it;
// a Forget empties it. The desktop alone keeps one: a browser may be shared, and the website's key
// isn't the page's to read (docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md).
import {
  type DehydratedState,
  dehydrateQuery,
  hashKey,
  hydrate,
  type Query,
  type QueryClient,
  type QueryKey,
} from "@tanstack/react-query";
import { useEffect, useState } from "react";
import type { ServerConnection } from "../../preload/bridge";
import { onTheWeb } from "../lib/platform";
import { isFiniteNumber, isOptional, isRecord, isString } from "../../shared/narrow";
import { keyedTimers, sleep } from "../lib/timers";
import COPY_SHAPES from "./copy-shapes.json";

/** Each kept read's shape, under the fixed words its key starts with (`people/named`): a digest of
 * the type its read returns, written out in full (`scripts/copy-shapes.ts`, which desktop-static
 * checks is current). */
export type CopyShapes = Readonly<Record<string, string>>;

/** The shape `key`'s read is in, by the longest start of it `shapes` has; null for a read it
 * doesn't know, which is never copied. */
export function shapeOf(key: QueryKey, shapes: CopyShapes = COPY_SHAPES): string | null {
  const words: string[] = [];
  for (const part of key) {
    if (typeof part !== "string") break;
    words.push(part);
  }
  for (let length = words.length; length > 0; length--) {
    const shape = shapes[words.slice(0, length).join("/")];
    if (shape) return shape;
  }
  return null;
}

/** Spread into a page's read: copied on this computer, held for the window's life rather than let
 * go five minutes after its page closes, and not read again by a page opening within seconds of
 * its last read, so a read asked ahead (app/page-reads.ts) isn't asked twice. */
export const kept = { meta: { kept: true }, gcTime: Infinity, staleTime: 5_000 } as const;

/** One read as the shelf keeps it, under its query's hash. */
export interface SavedRead {
  hash: string;
  /** The sign-in it belongs to (`ownerOf`). */
  owner: string;
  /** The shape it was written in (`shapeOf`): restored only while this app's is the same. */
  shape: string;
  /** When it was written, in ms. */
  at: number;
  read: DehydratedState["queries"][number];
}

/** Where the copy lives: IndexedDB in the app (`page-copy-shelf.ts`). */
export interface CopyShelf {
  /** Every read as kept, unchecked: an older app or a broken shelf may have written it. */
  all(): Promise<unknown[]>;
  put(read: SavedRead): Promise<void>;
  drop(hashes: string[]): Promise<void>;
  clear(): Promise<void>;
}

export interface PageCopy {
  /** Puts the copy's reads into the window; one already read this session is left as it is. */
  restore(): Promise<void>;
  /** Stops copying and empties the shelf. */
  forget(): Promise<void>;
  /** Empties the shelf and goes on copying: no read from before is written after. */
  empty(): Promise<void>;
  /** Stops copying, leaving the shelf as it is. */
  stop(): void;
  /** Writes the kept read under `hash` now, not a second on (`keepNow`). */
  writeNow(hash: string): void;
}

/** A copy older than this is let go rather than shown. */
const KEEP_MS = 7 * 24 * 3600_000;
/** A read is written this long after it changes, so a read polled every second is written at most
 * once a second, and only when what it holds changed. */
const WRITE_AFTER_MS = 1_000;
/** How long the window waits for the copy before drawing without it. */
const RESTORE_WAIT_MS = 500;

const isKept = (query: Query) => query.meta?.kept === true;

const QUERY_STATUSES: readonly unknown[] = ["pending", "error", "success"];
const FETCH_STATUSES: readonly unknown[] = ["fetching", "paused", "idle"];
const FETCH_DIRECTIONS: readonly unknown[] = ["forward", "backward"];

type Read = SavedRead["read"];

const isErrorOrNull = (value: unknown) => value === null || value instanceof Error;

function isFetchMeta(meta: unknown): meta is Read["state"]["fetchMeta"] {
  if (meta === null) return true;
  if (!isRecord(meta)) return false;
  return isOptional(
    meta.fetchMore,
    (more) => isRecord(more) && FETCH_DIRECTIONS.includes(more.direction),
  );
}

/** Every field of TanStack Query's `QueryState`; `data` is the read's own answer, any shape. */
function isQueryState(state: unknown): state is Read["state"] {
  return (
    isRecord(state) &&
    isFiniteNumber(state.dataUpdateCount) &&
    isFiniteNumber(state.dataUpdatedAt) &&
    isErrorOrNull(state.error) &&
    isFiniteNumber(state.errorUpdateCount) &&
    isFiniteNumber(state.errorUpdatedAt) &&
    isFiniteNumber(state.fetchFailureCount) &&
    isErrorOrNull(state.fetchFailureReason) &&
    isFetchMeta(state.fetchMeta) &&
    typeof state.isInvalidated === "boolean" &&
    QUERY_STATUSES.includes(state.status) &&
    FETCH_STATUSES.includes(state.fetchStatus)
  );
}

/** Every field of TanStack Query's `DehydratedQuery`, as `dehydrateQuery` writes it. */
function isDehydratedQuery(read: unknown): read is Read {
  return (
    isRecord(read) &&
    isString(read.queryHash) &&
    Array.isArray(read.queryKey) &&
    isQueryState(read.state) &&
    isFiniteNumber(read.dehydratedAt) &&
    isOptional(read.promise, (promise) => promise instanceof Promise) &&
    isOptional(read.meta, isRecord) &&
    isOptional(read.queryType, (type) => type === "infinite")
  );
}

/** A read as `write` saves it: its hash, owner and time, and the query as dehydrated. */
function isSavedRead(saved: unknown): saved is SavedRead {
  return (
    isRecord(saved) &&
    isString(saved.hash) &&
    isString(saved.owner) &&
    isString(saved.shape) &&
    isFiniteNumber(saved.at) &&
    isDehydratedQuery(saved.read)
  );
}

/** Copies `queries`' kept reads to `shelf` as they change, for `owner`, each in its shape. */
export function createPageCopy(
  queries: QueryClient,
  shelf: CopyShelf,
  owner: string,
  shapes: CopyShapes = COPY_SHAPES,
): PageCopy {
  // What each read held when last written (or restored): a read polled to the same answer keeps
  // the same data, which isn't written again.
  const written = new Map<string, unknown>();
  const waiting = keyedTimers<string>();
  let stopped = false;

  const write = (query: Query) => {
    const data = query.state.data;
    const shape = shapeOf(query.queryKey, shapes);
    if (
      stopped ||
      !shape ||
      query.state.status !== "success" ||
      written.get(query.queryHash) === data
    )
      return;
    written.set(query.queryHash, data);
    const saved = {
      hash: query.queryHash,
      owner,
      shape,
      at: Date.now(),
      read: dehydrateQuery(query),
    };
    shelf.put(saved).catch(() => written.delete(query.queryHash));
  };
  /** A kept read let go (a deleted chat's page) leaves the shelf too. */
  const drop = (hash: string) => {
    waiting.cancel(hash);
    written.delete(hash);
    shelf.drop([hash]).catch(() => undefined);
  };
  const unsubscribe = queries.getQueryCache().subscribe((event) => {
    if (stopped) return;
    if (event.type === "removed") {
      if (event.query.meta?.kept === true) drop(event.query.queryHash);
      return;
    }
    if (event.type !== "updated" || event.action.type !== "success") return;
    // The event types its query loosely (`any`); the cache hands back that same query, typed.
    const query = queries.getQueryCache().get(event.query.queryHash);
    if (!query || !isKept(query) || waiting.has(query.queryHash)) return;
    waiting.start(query.queryHash, WRITE_AFTER_MS, () => write(query));
  });
  const stop = () => {
    stopped = true;
    unsubscribe();
    waiting.cancelAll();
  };

  return {
    restore: async () => {
      const all = await shelf.all();
      const now = Date.now();
      const mine = all
        .filter(isSavedRead)
        .filter(
          (saved) =>
            saved.owner === owner &&
            now - saved.at < KEEP_MS &&
            saved.shape === shapeOf(saved.read.queryKey, shapes),
        );
      const gone = all
        .filter((saved) => !mine.some((read) => read === saved))
        .flatMap((saved) => (isRecord(saved) && isString(saved.hash) ? [saved.hash] : []));
      if (gone.length) await shelf.drop(gone).catch(() => undefined);
      if (stopped) return;
      for (const saved of mine) written.set(saved.hash, saved.read.state.data);
      hydrate(
        queries,
        { queries: mine.map((saved) => saved.read), mutations: [] },
        { defaultOptions: { queries: kept } },
      );
      // A copy is never taken as fresh: each page reads it again as it opens.
      const restored = new Set(mine.map((saved) => saved.hash));
      void queries.invalidateQueries({
        predicate: (query) => restored.has(query.queryHash),
        refetchType: "none",
      });
    },
    forget: async () => {
      stop();
      await shelf.clear();
    },
    empty: async () => {
      waiting.cancelAll();
      written.clear();
      await shelf.clear();
    },
    stop,
    writeNow: (hash) => {
      const query = queries.getQueryCache().get(hash);
      if (!query || !isKept(query)) return;
      waiting.cancel(hash);
      write(query);
    },
  };
}

/** Whose a copy is: a digest of the sign-in, never the key itself. Which reads of it this app may
 * draw is each read's own shape (`shapeOf`): an update keeps every read it didn't reshape (live
 * 2026-11-07 the update to 0.1.5, keyed by version, drew every page's grey lines again, and one
 * digest of the wire contract dropped the whole copy at every release after) and drops the rest
 * unread, as Grok Bot drops a kept slice whose own `schemaVersion` changed. */
export async function ownerOf(connection: ServerConnection): Promise<string> {
  const said = new TextEncoder().encode(`${connection.serverUrl} ${connection.token}`);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", said));
  return [...digest].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** The window's copy, for sign-out to forget. */
let open: { copy: PageCopy | null; shelf: CopyShelf | null } = { copy: null, shelf: null };

/** Forgets this computer's page copy: what sign-out does first, so the next person to use the
 * computer finds none of the user's pages on it. */
export async function forgetPageCopy(): Promise<void> {
  const { copy, shelf } = open;
  open = { copy: null, shelf };
  await (copy ? copy.forget() : shelf?.clear())?.catch(() => undefined);
}

/** Writes `key`'s kept read to this computer's copy now rather than a second on: what the user
 * just did (a card decided) is in the next window however soon this one closes. Live 2026-11-26 a
 * card decided within a second of a relaunch came back as waiting for a third of a second. */
export function keepNow(key: QueryKey): void {
  open.copy?.writeNow(hashKey(key));
}

/** Empties this computer's page copy and goes on copying: what a Forget does once the engine has
 * forgotten, so no page read before it keeps the forgotten words here, open or not. Each page reads
 * again as it opens. */
export async function emptyPageCopy(): Promise<void> {
  const { copy, shelf } = open;
  await (copy ? copy.empty() : shelf?.clear())?.catch(() => undefined);
}

async function openPageCopy(queries: QueryClient, shelf: CopyShelf): Promise<PageCopy | null> {
  const connection = await window.atlas.connection().catch(() => null);
  if (!connection?.token) return null;
  const copy = createPageCopy(queries, shelf, await ownerOf(connection));
  // A slow shelf never holds the window: the copy lands when it comes, under newer reads.
  await Promise.race([copy.restore().catch(() => undefined), sleep(RESTORE_WAIT_MS)]);
  return copy;
}

/** Restores the page copy into the window's `queries` and keeps it from then on; true once the
 * window may draw (restored, nothing to restore, or the wait given up). */
export function usePageCopy(queries: QueryClient, shelf: CopyShelf | null): boolean {
  const [ready, setReady] = useState(!shelf || onTheWeb());
  // eslint-disable-next-line effect-reads/no-restricted-syntax -- opens the page copy for the window's life and stops it after: a resource, not a read
  useEffect(() => {
    if (!shelf || onTheWeb()) return;
    let live = true;
    let copy: PageCopy | null = null;
    open = { copy: null, shelf };
    void openPageCopy(queries, shelf)
      .catch(() => null)
      .then((opened) => {
        if (!live) return opened?.stop();
        copy = opened;
        open = { copy, shelf };
        setReady(true);
      });
    return () => {
      live = false;
      copy?.stop();
      if (open.copy === copy) open = { copy: null, shelf: null };
    };
  }, [queries, shelf]);
  return ready;
}
