// The area's apps at its lane's end: up to three unconnected apps of the
// area's kinds that a listed starter needs, unless the board's own app shelf already shows them.
// Each opens Connectors on that app.
import { type Connector, connectorId } from "../../api/connectors";
import { connectorCategory } from "../connectors";
import type { Area, ListedStarter } from "./areas";
import { AppChip, AppsStop } from "./board";
import { appsFor } from "./work-words";

/** The most connect tiles that end the lane. */
export const MOST_CONNECT_TILES = 3;

/** How many of `starters` wait on `app`: those naming it, or needing its kind with none
 * connected. */
export function unlocks(app: Connector, starters: readonly ListedStarter[]): number {
  const category = connectorCategory(app);
  return starters.filter(
    (one) => !one.canRun && (one.app === connectorId(app) || (!one.app && one.needs === category)),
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
    const id = connectorId(app);
    if (app.status !== "off" || seen.has(id) || onBoard.has(id)) continue;
    seen.add(id);
    const needed = starters.filter((one) => !one.canRun && one.app === id).length;
    const ofKind = area.apps.includes(connectorCategory(app));
    const n = unlocks(app, starters);
    if (n === 0 || (!ofKind && needed === 0)) continue;
    offered.push({ app, unlocks: n });
  }
  return offered
    .sort((a, b) => Number(!!b.app.copy?.why) - Number(!!a.app.copy?.why) || b.unlocks - a.unlocks)
    .slice(0, MOST_CONNECT_TILES);
}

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
  return (
    <div data-area-apps="" className="contents">
      <AppsStop id="apps" label={appsFor(area)}>
        {apps.map(({ app }) => (
          <AppChip
            key={app.id}
            app={app}
            line={app.copy?.why || app.what || null}
            onOpen={() => onOpen(app)}
          />
        ))}
      </AppsStop>
    </div>
  );
}
