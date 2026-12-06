// A connect key at the end of `Start something` (FIX-SPEC-AREAS 4.3; FIX-SPEC-VISUAL V-R30;
// DESIGN-ROUND-START-TILES 2.1): an app of the area's kinds the user has not connected and a listed
// starter needs, three at most, unless the board already invites the user to connect it (ESO-170).
// A key too, a door to connect: a start key's row, fill and states; the app's mark where a start's
// glyph is, then the app's name and its line: why to connect it when the engine counted one (`why`:
// the days its site was in front), else the connector's own `what`, two lines at most, ending at a
// whole word as a whole start's line does (start-line.ts); `Connect` at its right end. A tile with
// a why comes first. The press opens that app's connect steps, which hold the one Connect key: the
// tile is the key, and `Connect` only says what it does.
import { useRef } from "react";
import type { Connector } from "../../api/connectors";
import { ROVING_ROW } from "../../components/use-roving-list";
import { connectorCategory } from "../connectors";
import { AppMark } from "./board";
import { useTileLit } from "../../lib/keyboard-focus";
import { cn } from "../../lib/utils";
import type { Area, ListedStarter } from "./areas";
import { KEY, keyLook, plainText, useFittedLine } from "./StarterTile";
import { CONNECT } from "./work-words";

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

/** The connect tiles for `area`: its kinds' apps the user has not connected that at least one
 * listed starter needs, those with a why first, then the most unlocked, three at most. An app whose id is in `onBoard` is
 * left out: the board already invites the user to it. */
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
  // One tile lit in the window (8.3 H14): keyboard-led, the one holding focus; else the one under
  // the pointer.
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
        className={cn(KEY, keyLook(raised))}
      >
        {/* The app's own mark, where a start's glyph would be. */}
        <span data-connect-app="" className={APP_KEY_SEAT}>
          <AppMark c={app} />
        </span>
        <span data-key-words="" className="flex min-w-0 flex-1 flex-col">
          <span className="line-clamp-2 min-w-0 text-meta font-medium text-ink [overflow-wrap:anywhere]">
            {app.name}
          </span>
          {/* Its own line where a start's sentence would be, at rest; only characters end it. */}
          <span
            ref={lineRef}
            data-connect-line=""
            data-line-form={line.form}
            className="text-faint text-ink-3"
          >
            {plainText(line)}
          </span>
        </span>
        <span data-connect-word="" className="flex-none text-faint font-medium text-ink">
          {CONNECT}
        </span>
      </button>
    </li>
  );
}
