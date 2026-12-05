// A connect key at the end of `Start something`: an app the starters need, not connected yet.
import { useRef } from "react";
import type { Connector } from "../../api/connectors";
import { ROVING_ROW } from "../../components/use-roving-list";
import { connectorCategory } from "../connectors";
import { AppMark } from "./board";
import { useTileLit } from "../../lib/keyboard-focus";
import { cn } from "../../lib/utils";
import type { Area, ListedStarter } from "./areas";
import { APP_SEAT, KEY, keyLook, plainText, useFittedLine } from "./StarterTile";
import { CONNECT } from "./work-words";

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
    <li className="flex min-w-0 flex-col gap-1">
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
        className={cn(KEY, keyLook(raised))}
      >
        <span data-key-top="" className="flex h-6 items-center justify-between gap-2">
          <span data-connect-app="" className={APP_SEAT}>
            <AppMark c={app} />
          </span>
          <span data-connect-word="" className="flex-none text-faint font-medium text-ink">
            {CONNECT}
          </span>
        </span>
        <span data-key-words="" className="relative mt-auto flex min-w-0 flex-col">
          <span className="line-clamp-2 min-w-0 text-title font-medium text-ink [overflow-wrap:anywhere]">
            {app.name}
          </span>
          <span
            ref={lineRef}
            data-connect-line=""
            data-line-form={line.form}
            className="mt-0.5 text-faint text-ink-3"
          >
            {plainText(line)}
          </span>
        </span>
      </button>
    </li>
  );
}
