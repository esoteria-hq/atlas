// What Atlas watches: the products of the connected apps Atlas reads, from source health
// (`source.list`) rather than sign-in alone.
import { useQuery } from "@tanstack/react-query";
import type { SourceHealth, SourceListResult } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { useOutOfDate } from "../../components/out-of-date";
import { cap } from "../../lib/words";

function watched(source: SourceHealth, sources: SourceListResult): boolean {
  if (source.state === "unavailable" || source.state === "paused") return false;
  const declared =
    sources.catalogue.find((app) => app.provider === source.provider)?.products ?? [];
  return declared.length === 0 || declared.includes(source.product);
}

type Named = Pick<Connector, "id" | "name"> & { connector?: string | null };

function appName(source: SourceHealth, products: number, connectors: readonly Named[]): string {
  const connection = connectors.find((c) => c.id === source.connection_id);
  const tile =
    connection && (connection.connector ?? connection.id) === source.provider
      ? connection
      : connectors.find((c) => c.id === source.provider);
  if (tile) return tile.name;
  return products === 1 ? source.product : cap(source.provider);
}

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
