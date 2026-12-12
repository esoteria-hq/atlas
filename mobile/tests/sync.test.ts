import { test } from "node:test";
import assert from "node:assert/strict";
import { dehydrate, QueryClient, QueryObserver } from "@tanstack/react-query";
import { createStorage, namespace } from "../src/cache";
import { restorePages, snapshot } from "../src/sync/pages";
import { pageUpdates } from "../src/sync/events";

const day = 86_400_000;
const now = Date.now();
function keep(client: QueryClient, name: string, data: string, at = now) {
  client.setQueryDefaults([name], { meta: { cache: true } });
  client.setQueryData([name], data, { updatedAt: at });
}
test("a new page never extends the lifetime of an older page", () => {
  const source = new QueryClient();
  keep(source, "old", "yesterday", now - 6 * day);
  keep(source, "fresh", "today");
  source.setQueryData(["private"], "sensitive");
  const saved = snapshot(source, now);
  assert.doesNotMatch(saved!, /sensitive/);
  const restored = new QueryClient();
  restorePages(restored, saved, now + 2 * day);
  assert.equal(restored.getQueryData(["old"]), undefined);
  assert.equal(restored.getQueryData(["fresh"]), "today");
  assert.equal(restored.getQueryState(["fresh"])?.dataUpdatedAt, now);
  restorePages(restored, "bad", now);
  assert.equal(snapshot(restored, now + 8 * day), null);
});
test("a single oversized page does not evict other offline pages", () => {
  const source = new QueryClient();
  keep(source, "list", "read this", now - 30);
  keep(source, "history", "a".repeat(2_000_000));
  const restored = new QueryClient();
  restorePages(restored, snapshot(source, now), now);
  assert.equal(restored.getQueryData(["history"]), undefined);
  assert.equal(restored.getQueryData(["list"]), "read this");
});
test("a retired session cannot restore data after a sign-out", () => {
  const storage = createStorage();
  const old = namespace(storage, "phone");
  old.set("draft", "private");
  old.retire();
  storage.removeProfile("phone");
  old.set("draft", "late");
  const current = namespace(storage, "phone");
  assert.equal(current.get("draft"), null);
  current.set("draft", "new");
  assert.equal(old.get("draft"), null);
});
test("a burst of connection events during the initial calendar read triggers one follow-up", async () => {
  const q = new QueryClient();
  const updates = pageUpdates(q);
  let first!: () => void;
  const loading = new Promise<void>((resolve) => {
    first = resolve;
  });
  let reads = 0;
  const observer = new QueryObserver(q, {
    queryKey: ["calendar", "home"],
    queryFn: async () => {
      if (++reads === 1) await loading;
      return reads;
    },
  });
  const unsubscribe = observer.subscribe(() => {});
  updates.changed(["connections"]);
  updates.changed(["connections", "calendar"]);
  updates.changed(["calendar"]);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(reads, 1);
  first();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(q.getQueryData(["calendar", "home"]), 2);
  assert.equal(reads, 2);
  unsubscribe();
  updates.close();
  q.clear();
});
test("an upgrade keeps recent opt-in data from the previous profile snapshot", () => {
  const source = new QueryClient();
  keep(source, "documents", "offline");
  keep(source, "expired", "stale", now - 9 * day);
  source.setQueryData(["no-cache"], "private");
  const next = new QueryClient();
  restorePages(
    next,
    JSON.stringify({ at: now, state: dehydrate(source) }),
    now,
  );
  assert.equal(next.getQueryData(["documents"]), "offline");
  assert.equal(next.getQueryData(["expired"]), undefined);
  assert.equal(next.getQueryData(["no-cache"]), undefined);
});
