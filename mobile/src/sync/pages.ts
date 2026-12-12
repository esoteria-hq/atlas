import { dehydrate, hashKey, type QueryClient } from "@tanstack/react-query";

const week = 7 * 86400000;
function recent(at: number, now: number) {
  return Number.isFinite(at) && at <= now && now - at < week;
}

/** Preserve the last successful data through a failed reconnect. Never persist mutations,
 * request errors, or a request that was in flight at suspension. */
export function snapshot(client: QueryClient, now = Date.now()) {
  const { queries } = dehydrate(client, {
    shouldDehydrateMutation: () => false,
    shouldDehydrateQuery: (q) =>
      q.meta?.cache === true &&
      q.state.data !== undefined &&
      recent(q.state.dataUpdatedAt, now),
  });
  const encoded: string[] = [];
  let left = 2_000_000;
  for (const { queryKey, state } of queries.sort(
    (a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt,
  )) {
    if (encoded.length === 30) break;
    const item = JSON.stringify({
      queryKey,
      data: state.data,
      at: state.dataUpdatedAt,
    });
    if (item.length + 2 > left) continue;
    encoded.push(item);
    left -= item.length + 2;
  }
  return encoded.length ? "[" + encoded.join(",") + "]" : null;
}

export function restorePages(
  client: QueryClient,
  value: string | null,
  now = Date.now(),
) {
  if (!value) return;
  try {
    const stored = JSON.parse(value);
    const legacy = !Array.isArray(stored);
    const items = legacy ? stored?.state?.queries : stored;
    if (!Array.isArray(items)) return;
    for (const entry of items.slice(0, 30)) {
      if (legacy && entry?.meta?.cache !== true) continue;
      const item = legacy
        ? {
            queryKey: entry.queryKey,
            data: entry.state?.data,
            at: entry.state?.dataUpdatedAt,
          }
        : entry;
      if (
        !Array.isArray(item?.queryKey) ||
        typeof item.queryKey[0] !== "string" ||
        !recent(item.at, now) ||
        item.data === undefined
      )
        continue;
      const { queryKey, data, at } = item;
      client.setQueryData(queryKey, data, { updatedAt: at });
      const query = client.getQueryCache().get(hashKey(queryKey));
      if (query) query.setOptions({ ...query.options, meta: { cache: true } });
    }
  } catch {
    // Discard an unreadable copy. The server is authoritative.
  }
}
