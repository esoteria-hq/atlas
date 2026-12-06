// What Atlas is watching: the connected apps Atlas reads and how many routines are on.
import { useQuery } from "@tanstack/react-query";
import type { SourceHealth, SourceListResult } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { useRoutines } from "../../api/routines";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { cap } from "../../lib/words";
import { cn } from "../../lib/utils";

const andList = (words: readonly string[]) =>
  words.length <= 1 ? (words[0] ?? "") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;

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

function byApp(sources: readonly SourceHealth[], connectors: readonly Named[]): string[] {
  const apps = new Map<string, SourceHealth[]>();
  for (const source of sources) {
    const key = `${source.connection_id}|${source.provider}`;
    apps.set(key, [...(apps.get(key) ?? []), source]);
  }
  return [...apps.values()].flatMap((products) => {
    const [first] = products;
    if (!first) return [];
    const app = appName(first, products.length, connectors);
    const named = products.map((p) => p.product).filter((p) => p !== app && p !== first.provider);
    return [named.length ? `${app}: ${andList(named)}` : app];
  });
}

const readingNow = (sources: SourceListResult) =>
  sources.connections.filter((s) => watched(s, sources) && s.state !== "interrupted");

export const isWatching = (sources: SourceListResult) => readingNow(sources).length > 0;

export function watchingSaid(
  sources: SourceListResult,
  connectors: readonly Named[],
  routinesOn: number,
  { routines = true }: { routines?: boolean } = {},
): string {
  const reading = readingNow(sources);
  const unreachable = sources.connections.filter(
    (s) => watched(s, sources) && s.state === "interrupted",
  );
  const paused = sources.connections.some((s) => s.state === "paused");
  const said = [
    reading.length
      ? `Watching ${byApp(reading, connectors).join("; ")}`
      : paused
        ? "Watching is paused"
        : unreachable.length
          ? ""
          : "Not watching any apps yet",
    unreachable.length ? `Can't reach ${byApp(unreachable, connectors).join("; ")}` : "",
    routines && routinesOn ? `${routinesOn} ${routinesOn === 1 ? "routine" : "routines"} on` : "",
  ];
  return said.filter(Boolean).join(" · ");
}

export function Watching({
  className,
  appsOnly = false,
}: {
  className?: string;
  appsOnly?: boolean;
}) {
  const engine = useEngine();
  const routines = useRoutines();
  const connectors = useConnectors();
  const read = useQuery({
    queryKey: ["source-health"],
    queryFn: () => engine.request("source.list", {}),
    ...kept,
    refetchInterval: 15_000,
  });
  const outOfDate = useOutOfDate([read]);
  if (!read.data) return null;
  const on = (routines.data?.routines ?? []).filter((routine) => routine.on).length;
  const said = watchingSaid(read.data, connectors.data?.connectors ?? [], on, {
    routines: !appsOnly,
  });
  if (appsOnly && !said.startsWith("Watching") && !said.includes("Can't reach")) return null;
  // No live dot (bar 4.4: no dots but the books' and the light): the words say it.
  return (
    <>
      <p className={cn("m-0 text-meta text-ink-2", className)}>{said}</p>
      {outOfDate && <OutOfDateNote className={className} />}
    </>
  );
}
