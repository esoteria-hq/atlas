// The page copy: what a page last showed, kept on this computer for the next window to open with,
// for one sign-in and one shape of what it holds, a week at most, and forgotten at sign-out.
import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { DESKTOP_VERSION } from "../../src/shared/client-version";
import { createPageCopy, kept, ownerOf, shapeOf } from "../../src/renderer/api/page-copy";
import { memoryShelf } from "./memory-shelf";

const ROLODEX = ["people", "pages", ""];
const PEOPLE = { pages: [{ path: "people/priya-shah.md", name: "Priya Shah" }] };

/** A window's reads, as MainWindow makes them. */
const windowReads = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

/** The Rolodex read as its page makes it: kept. */
const readRolodex = (queries: QueryClient, answer: unknown = PEOPLE) =>
  queries.fetchQuery({ queryKey: ROLODEX, queryFn: async () => answer, ...kept });

describe("the page copy", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("opens the next window with what a page last showed, before anything is asked", async () => {
    const shelf = memoryShelf();
    const first = windowReads();
    createPageCopy(first, shelf, "me");
    await readRolodex(first);
    await vi.runAllTimersAsync();

    const next = windowReads();
    await createPageCopy(next, shelf, "me").restore();

    // Shown at once as the page opens, and read again behind it: the copy is never taken as fresh.
    const asked = vi.fn(async () => ({ pages: [] }));
    const page = new QueryObserver(next, { queryKey: ROLODEX, queryFn: asked, ...kept });
    expect(page.getCurrentResult().data).toEqual(PEOPLE);
    const stop = page.subscribe(() => undefined);
    expect(asked).toHaveBeenCalledOnce();
    stop();
  });

  it("copies only the reads a page keeps", async () => {
    const shelf = memoryShelf();
    const queries = windowReads();
    createPageCopy(queries, shelf, "me");
    await queries.fetchQuery({ queryKey: ["email-thread", "t1"], queryFn: async () => "Hi" });
    await vi.runAllTimersAsync();

    expect(shelf.reads.size).toBe(0);
  });

  it("writes a read again only when what it holds changed", async () => {
    const shelf = memoryShelf();
    const put = vi.spyOn(shelf, "put");
    const queries = windowReads();
    createPageCopy(queries, shelf, "me");
    await readRolodex(queries);
    await vi.runAllTimersAsync();
    await queries.refetchQueries({ queryKey: ROLODEX });
    await vi.runAllTimersAsync();
    expect(put).toHaveBeenCalledTimes(1);

    await queries.fetchQuery({
      queryKey: ROLODEX,
      queryFn: async () => ({ pages: [] }),
      ...kept,
      staleTime: 0,
    });
    await vi.runAllTimersAsync();
    expect(put).toHaveBeenCalledTimes(2);
    expect(shelf.reads.values().next().value?.read.state.data).toEqual({ pages: [] });
  });

  it("keeps another sign-in's copy out of this window, and drops it", async () => {
    const shelf = memoryShelf();
    const theirs = windowReads();
    createPageCopy(theirs, shelf, "someone else");
    await readRolodex(theirs);
    await vi.runAllTimersAsync();

    const mine = windowReads();
    await createPageCopy(mine, shelf, "me").restore();

    expect(mine.getQueryData(ROLODEX)).toBeUndefined();
    expect(shelf.reads.size).toBe(0);
  });

  it("lets a copy older than a week go", async () => {
    const shelf = memoryShelf();
    const first = windowReads();
    createPageCopy(first, shelf, "me");
    await readRolodex(first);
    await vi.runAllTimersAsync();
    vi.setSystemTime(Date.now() + 8 * 24 * 3600_000);

    const next = windowReads();
    await createPageCopy(next, shelf, "me").restore();

    expect(next.getQueryData(ROLODEX)).toBeUndefined();
    expect(shelf.reads.size).toBe(0);
  });

  it("forgets everything at sign-out and copies nothing after", async () => {
    const shelf = memoryShelf();
    const queries = windowReads();
    const copy = createPageCopy(queries, shelf, "me");
    await readRolodex(queries);
    await vi.runAllTimersAsync();

    await copy.forget();
    await readRolodex(queries, { pages: [] });
    await queries.refetchQueries({ queryKey: ROLODEX });
    await vi.runAllTimersAsync();

    expect(shelf.reads.size).toBe(0);
  });

  it("lets go of a copy an older app or a broken shelf left, and restores the rest", async () => {
    const shelf = memoryShelf();
    const first = windowReads();
    createPageCopy(first, shelf, "me");
    await readRolodex(first);
    await vi.runAllTimersAsync();
    const [good] = shelf.reads.values();
    const broken: unknown[] = [
      { ...good, hash: "no-time", at: "yesterday" },
      { ...good, hash: "no-read", read: "Priya Shah" },
      { ...good, hash: "no-state", read: { ...good?.read, state: null } },
      "junk",
      null,
    ];
    const stored = shelf.all;
    shelf.all = async () => [...(await stored()), ...broken];
    const drop = vi.spyOn(shelf, "drop");

    const next = windowReads();
    await createPageCopy(next, shelf, "me").restore();

    expect(next.getQueryData(ROLODEX)).toEqual(PEOPLE);
    expect(drop).toHaveBeenCalledExactlyOnceWith(["no-time", "no-read", "no-state"]);
  });

  it("lets go of a copy whose read is whole in its status and time but wrong elsewhere", async () => {
    const shelf = memoryShelf();
    const first = windowReads();
    createPageCopy(first, shelf, "me");
    await readRolodex(first);
    await vi.runAllTimersAsync();
    const [good] = shelf.reads.values();
    const read = good?.read;
    const state = read?.state;
    const broken: unknown[] = [
      { ...good, hash: "no-dehydrated-at", read: { ...read, dehydratedAt: undefined } },
      { ...good, hash: "bad-meta", read: { ...read, meta: "kept" } },
      { ...good, hash: "bad-query-type", read: { ...read, queryType: "endless" } },
      { ...good, hash: "bad-fetch-status", read: { ...read, state: { ...state, fetchStatus: 1 } } },
      { ...good, hash: "no-count", read: { ...read, state: { ...state, dataUpdateCount: null } } },
      { ...good, hash: "bad-error", read: { ...read, state: { ...state, error: "boom" } } },
      { ...good, hash: "bad-flag", read: { ...read, state: { ...state, isInvalidated: "no" } } },
      { ...good, hash: "bad-meta-fetch", read: { ...read, state: { ...state, fetchMeta: 3 } } },
    ];
    const stored = shelf.all;
    shelf.all = async () => [...(await stored()), ...broken];
    const drop = vi.spyOn(shelf, "drop");

    const next = windowReads();
    await createPageCopy(next, shelf, "me").restore();

    expect(next.getQueryData(ROLODEX)).toEqual(PEOPLE);
    expect(drop).toHaveBeenCalledExactlyOnceWith([
      "no-dehydrated-at",
      "bad-meta",
      "bad-query-type",
      "bad-fetch-status",
      "no-count",
      "bad-error",
      "bad-flag",
      "bad-meta-fetch",
    ]);
  });

  it("holds a restored read for the window's life, opened or not", async () => {
    const shelf = memoryShelf();
    const first = windowReads();
    createPageCopy(first, shelf, "me");
    await readRolodex(first);
    await vi.runAllTimersAsync();

    const next = windowReads();
    await createPageCopy(next, shelf, "me").restore();
    await vi.advanceTimersByTimeAsync(60 * 60_000);

    expect(next.getQueryData(ROLODEX)).toEqual(PEOPLE);
  });
});

describe("whose copy it is", () => {
  it("names the sign-in and the shape of what it holds, never the key itself", async () => {
    const owner = await ownerOf({ serverUrl: "https://atlas.example", token: "secret-key" });

    expect(owner).not.toContain("secret-key");
    expect(owner).not.toBe(await ownerOf({ serverUrl: "https://atlas.example", token: "other" }));
    expect(owner).toBe(await ownerOf({ serverUrl: "https://atlas.example", token: "secret-key" }));
  });

  it("belongs to the sign-in alone, never to the app's version or build", async () => {
    // Live 2026-11-07 updating to 0.1.5 threw every page's copy away: every page drew grey lines
    // again. Each read now carries its own shape (below), so an update keeps what it didn't reshape.
    const owner = await ownerOf({ serverUrl: "https://atlas.example", token: "secret-key" });

    expect(owner).toMatch(/^[0-9a-f]{64}$/);
    expect(owner).not.toContain(DESKTOP_VERSION);
  });
});

describe("an app update", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const ROUTINES = ["routines"];
  const copyWith = async (shapes: Record<string, string>) => {
    const shelf = memoryShelf();
    const before = windowReads();
    createPageCopy(before, shelf, "me", shapes);
    await readRolodex(before);
    await before.fetchQuery({ queryKey: ROUTINES, queryFn: async () => ["Monday"], ...kept });
    await vi.runAllTimersAsync();
    return shelf;
  };

  it("keeps every read whose shape it left as it was, and drops only those it changed", async () => {
    // Every release so far changed the wire contract, so a copy owned by one digest of it was
    // dropped whole by every update (ESO-484): each read is now kept or dropped by its own shape.
    const shelf = await copyWith({ "people/pages": "p1", routines: "r1" });

    const after = windowReads();
    await createPageCopy(after, shelf, "me", { "people/pages": "p1", routines: "r2" }).restore();

    expect(after.getQueryData(ROLODEX)).toEqual(PEOPLE);
    expect(after.getQueryData(ROUTINES)).toBeUndefined();
    expect([...shelf.reads.values()].map((saved) => saved.read.queryKey)).toEqual([ROLODEX]);
  });

  it("drops a read whose key this app no longer keeps", async () => {
    const shelf = await copyWith({ "people/pages": "p1", routines: "r1" });

    const after = windowReads();
    await createPageCopy(after, shelf, "me", { routines: "r1" }).restore();

    expect(after.getQueryData(ROLODEX)).toBeUndefined();
    expect(after.getQueryData(ROUTINES)).toEqual(["Monday"]);
  });

  it("never copies a kept read whose shape it doesn't know", async () => {
    const shelf = await copyWith({ routines: "r1" });

    expect([...shelf.reads.values()].map((saved) => saved.read.queryKey)).toEqual([ROUTINES]);
  });

  it("knows the shape of a read by the longest start of its key it has one for", () => {
    const shapes = { trail: "t", "trail/home/today": "h" };

    expect(shapeOf(["trail", ""], shapes)).toBe("t");
    expect(shapeOf(["trail", "home", "today"], shapes)).toBe("h");
    expect(shapeOf(["trails"], shapes)).toBeNull();
  });
});
