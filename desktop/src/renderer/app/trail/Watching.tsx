// What Atlas watches (REDESIGN-R5 12): the products of the connected apps Atlas reads, from source
// health (`source.list`) rather than sign-in alone. Routines lists them as What routines can read.
import { useQuery } from "@tanstack/react-query";
import type { SourceHealth, SourceListResult } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { useOutOfDate } from "../../components/out-of-date";
import { cap } from "../../lib/words";

/** Whether Atlas watches this product of a connected app: not switched off or paused, and one of
 * the products its app tells Atlas of changes in, or, for an app that tells of none, the app
 * itself, which Atlas reads on its rounds. A product only read while Atlas works (Google
 * Contacts) isn't watched. */
function watched(source: SourceHealth, sources: SourceListResult): boolean {
  if (source.state === "unavailable" || source.state === "paused") return false;
  const declared =
    sources.catalogue.find((app) => app.provider === source.provider)?.products ?? [];
  return declared.length === 0 || declared.includes(source.product);
}

type Named = Pick<Connector, "id" | "name"> & { connector?: string | null };

/** An app's name: its connection's tile, else its connector's; else, for one product (a Mac's
 * iMessage), that product. */
function appName(source: SourceHealth, products: number, connectors: readonly Named[]): string {
  const connection = connectors.find((c) => c.id === source.connection_id);
  const tile =
    connection && (connection.connector ?? connection.id) === source.provider
      ? connection
      : connectors.find((c) => c.id === source.provider);
  if (tile) return tile.name;
  return products === 1 ? source.product : cap(source.provider);
}

/** Each product by name, or its app's name where the product is the app: "Gmail", "Calendar",
 * "HubSpot", "iMessage". */
function byName(sources: readonly SourceHealth[], connectors: readonly Named[]): string[] {
  const apps = new Map<string, SourceHealth[]>();
  for (const source of sources) {
    const key = `${source.connection_id}|${source.provider}`;
    apps.set(key, [...(apps.get(key) ?? []), source]);
  }
  const names = [...apps.values()].flatMap((products) => {
    const [first] = products;
    if (!first) return [];
    const app = appName(first, products.length, connectors);
    const named = products.map((p) => p.product).filter((p) => p !== app && p !== first.provider);
    return named.length ? named : [app];
  });
  return [...new Set(names)];
}

/** What Atlas reads now, what it can't reach, and whether watching is paused: never that nothing
 * is watched while an app is connected. */
export interface WatchedApps {
  reading: string[];
  unreachable: string[];
  paused: boolean;
}

export function watchedApps(sources: SourceListResult, connectors: readonly Named[]): WatchedApps {
  const watching = sources.connections.filter((s) => watched(s, sources));
  return {
    reading: byName(
      watching.filter((s) => s.state !== "interrupted"),
      connectors,
    ),
    unreachable: byName(
      watching.filter((s) => s.state === "interrupted"),
      connectors,
    ),
    paused: sources.connections.some((s) => s.state === "paused"),
  };
}

/** What Atlas watches, read again every 15 s, and whether those reads keep failing; null until
 * source health is read. */
export function useWatchedApps(): (WatchedApps & { outOfDate: boolean }) | null {
  const engine = useEngine();
  const connectors = useConnectors().data?.connectors ?? [];
  const read = useQuery({
    queryKey: ["source-health"],
    queryFn: () => engine.request("source.list", {}),
    // Kept, so Routines opens with its apps rather than drawing them a moment later.
    ...kept,
    refetchInterval: 15_000,
  });
  const outOfDate = useOutOfDate([read]);
  return read.data ? { ...watchedApps(read.data, connectors), outOfDate } : null;
}
