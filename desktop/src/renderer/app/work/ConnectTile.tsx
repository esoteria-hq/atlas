// Connect keys in the area's dedicated Apps strip below Start something: up to three unconnected
// apps of the area's kinds that a listed starter needs, unless the board's own app shelf already
// shows them. Each is a quiet chalk card that opens Connectors on that app.
import { useRef } from "react";
import type { Connector } from "../../api/connectors";
import { SectionLabel } from "../../components/page";
import { ROVING_ROW } from "../../components/use-roving-list";
import { connectorCategory } from "../connectors";
import { AppMark } from "./board";
import { useTileLit } from "../../lib/keyboard-focus";
import { cn } from "../../lib/utils";
import type { Area, ListedStarter } from "./areas";
import { KEY, keyLook, plainText, useFittedLine } from "./StarterTile";
import { appsFor, CONNECT } from "./work-words";

/** The app's mark at a start's seat size, 34 px. */
const APP_KEY_SEAT = "flex flex-none [&>span]:size-[34px] [&>span]:rounded-[10px]";

/** The most connect tiles that end the grid. */
export const MOST_CONNECT_TILES = 3;

const idOf = (c: Pick<Connector, "id" | "connector">) => c.connector ?? c.id;

/** How many of `starters` wait on `app`: those naming it, or needing its kind with none connected. */
export function unlocks(app: Connector, starters: readonly ListedStarter[]): number {
  const category = connectorCategory(app);
  return starters.filter(
    (one) => !one.canRun && (one.app === idOf(app) || (!one.app && one.needs === category)),
  ).length;
}

/** Those with a why first, then the most unlocked, three at most, none in `onBoard`. */
export function connectTilesFor(
  area: Pick<Area, "apps">,
  starters: readonly ListedStarter[],
  connectors: readonly Connector[],
  onBoard: ReadonlySet<string> = new Set(),
): { app: Connector; unlocks: number }[] {
  const seen = new Set<string>();
  const offered: { app: Connector; unlocks: number }[] = [];
  for (const app of connectors) {
    if (app.status !== "off" || seen.has(idOf(app)) || onBoard.has(idOf(app))) continue;
    seen.add(idOf(app));
    const needed = starters.filter((one) => !one.canRun && one.app === idOf(app)).length;
    const ofKind = area.apps.includes(connectorCategory(app));
    const n = unlocks(app, starters);
    if (n === 0 || (!ofKind && needed === 0)) continue;
    offered.push({ app, unlocks: n });
  }
  return offered
    .sort((a, b) => Number(!!b.app.why) - Number(!!a.app.why) || b.unlocks - a.unlocks)
    .slice(0, MOST_CONNECT_TILES);
}

export function ConnectTile({ app, onOpen }: { app: Connector; onOpen: () => void }) {
  const { lit: raised, on } = useTileLit();
  const key = useRef<HTMLButtonElement>(null);
  const lineRef = useRef<HTMLSpanElement>(null);
  const said = app.why || app.what;
  const line = useFittedLine({ say: said, whole: true }, key, lineRef, false);
  return (
    <li className="min-w-0">
      <button
        ref={key}
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        data-connect-tile=""
        data-tile-cell=""
        aria-label={app.name}
        aria-description={[CONNECT, said].filter(Boolean).join(". ")}
        onClick={onOpen}
        {...on}
        className={cn(KEY, "h-full", keyLook(raised, "bg-paper shadow-(--shadow-line)"))}
      >
        {/* The app's own mark, where a start's glyph would be. */}
        <span data-connect-app="" className={APP_KEY_SEAT}>
          <AppMark c={app} />
        </span>
        <span data-key-words="" className="flex min-w-0 flex-1 flex-col">
          <span className="line-clamp-2 min-w-0 text-meta font-medium text-ink [overflow-wrap:anywhere]">
            {app.name}
          </span>
          <span
            ref={lineRef}
            data-connect-line=""
            data-line-form={line.form}
            className="text-faint text-ink-3"
          >
            {plainText(line)}
          </span>
        </span>
        <span
          data-connect-word=""
          className="inline-flex h-7 flex-none items-center rounded-full bg-paper-2 px-3 text-faint font-medium text-ink shadow-(--shadow-edge)"
        >
          {CONNECT}
        </span>
      </button>
    </li>
  );
}

/** Uniform 3-column Apps strip below Start something, separated from the starters. */
export const APPS_GRID =
  "m-0 grid list-none grid-cols-1 gap-2.5 p-0 min-[640px]:grid-cols-2 min-[960px]:grid-cols-3";

export function AreaApps({
  area,
  apps,
  onOpen,
}: {
  area: Pick<Area, "label">;
  apps: readonly { app: Connector; unlocks: number }[];
  onOpen: (app: Connector) => void;
}) {
  if (!apps.length) return null;
  const label = appsFor(area);
  return (
    <section aria-label={label} data-area-apps="" className="flex flex-col gap-3">
      <SectionLabel as="h2">{label}</SectionLabel>
      <ul className={APPS_GRID} aria-label={label}>
        {apps.map(({ app }) => (
          <ConnectTile key={app.id} app={app} onOpen={() => onOpen(app)} />
        ))}
      </ul>
    </section>
  );
}
