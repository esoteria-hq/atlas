// Add an app: everything the user can connect now, each kind of app a group of its own on
// Connectors' lane (ConnectorsBody.tsx), its apps in columns.
import type { McpPresetView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import type { Light } from "../../lib/lights";
import { WalkGroup } from "../../components/walk";
import { AppTile, ConnectorMark, OFFLINE, type Place } from "./connector-parts";
import { canConnect, NOT_SWITCHED_ON, worksOffline } from "./connector-words";
import {
  CATEGORIES,
  categoryForShelf,
  categoryName,
  connectorCategory,
  matchesPreset,
  namesCategory,
  presetCategory,
} from "./connector-categories";
import { categoryLight } from "./category-light";
import { HostedMcpTile } from "./HostedMcpCatalog";

/** The group a link names: a group's own name, a category, or an engine shelf such as "crm". */
export function stopOf(named: string | null | undefined): string | null {
  if (!named) return null;
  if (namesCategory(named)) return categoryName(categoryForShelf(named));
  return named.charAt(0) === named.charAt(0).toLowerCase() ? null : named;
}

/** Up to this many apps to add stand as cards, their logos large; more are rows in columns. */
const CARDS_MOST = 24;

type Tile =
  | { kind: "builtin"; key: string; name: string; connector: Connector }
  | { kind: "hosted"; key: string; name: string; preset: McpPresetView };

interface AddGroup {
  name: string;
  light: Light;
  tiles: readonly Tile[];
}

const locked = (tile: Tile) =>
  tile.kind === "builtin" ? tile.connector.status === "unavailable" : !tile.preset.offered;

/** What can be added, by kind. What Atlas can't connect yet shows only when it is looked for. */
export function addGroups({
  rows,
  presets,
  find,
}: {
  rows: readonly Connector[];
  presets: readonly McpPresetView[];
  find: string;
}): readonly AddGroup[] {
  const searching = find.trim() !== "";
  const apps = searching ? rows : rows.filter((c) => canConnect(c) || c.status === "on");
  const hosted = presets.filter((p) => (searching ? matchesPreset(p, find) : p.offered));
  return CATEGORIES.map(({ id, name }) => ({
    name,
    light: categoryLight(id),
    tiles: [
      ...apps
        .filter((c) => connectorCategory(c) === id)
        .map((c): Tile => ({ kind: "builtin", key: `add:${c.id}`, name: c.name, connector: c })),
      ...hosted
        .filter((p) => presetCategory(p) === id)
        .map((p): Tile => ({ kind: "hosted", key: `hosted:${p.id}`, name: p.name, preset: p })),
    ].sort((a, b) => Number(locked(a)) - Number(locked(b)) || a.name.localeCompare(b.name)),
  })).filter((group) => group.tiles.length > 0);
}

/** By how many there are, never by what is typed, so finding one never changes the look. */
export const asCards = (list: readonly Connector[], presets: readonly McpPresetView[]) =>
  list.filter(canConnect).length + presets.filter((p) => p.offered).length <= CARDS_MOST;

export function AddAnApp({
  groups,
  nothing,
  cards,
  offline,
  onConnect,
  onManage,
  onConnectPreset,
}: {
  groups: readonly AddGroup[];
  /** What it says when there is nothing to add; null while Find leaves nothing here. */
  nothing: string | null;
  cards: boolean;
  offline: boolean;
  onConnect: (c: Connector) => void;
  onManage: (c: Connector) => void;
  onConnectPreset: (preset: McpPresetView) => void;
}) {
  if (groups.length === 0 && !nothing) return null;
  return (
    <div
      role="region"
      aria-label="Add an app"
      data-ui-anchor="add-more"
      className="flex min-h-0 flex-none gap-10"
    >
      {nothing && groups.length === 0 && (
        <p className="m-0 w-[190px] self-center text-meta text-ink-3">{nothing}</p>
      )}
      {groups.map((group) => (
        <WalkGroup
          key={group.name}
          name={group.name}
          count={group.tiles.length}
          className={cards ? "lane-tiles" : "lane-rows"}
        >
          {group.tiles.map((tile) =>
            tile.kind === "builtin" ? (
              <ConnectorTile
                key={tile.key}
                c={tile.connector}
                place={{ key: tile.key, light: group.light, card: cards }}
                offline={offline}
                onConnect={() => onConnect(tile.connector)}
                onManage={() => onManage(tile.connector)}
              />
            ) : (
              <HostedMcpTile
                key={tile.key}
                preset={tile.preset}
                place={{ key: tile.key, light: group.light, card: cards }}
                offline={offline}
                onConnect={onConnectPreset}
              />
            ),
          )}
        </WalkGroup>
      ))}
    </div>
  );
}

function ConnectorTile({
  c,
  place,
  offline,
  onConnect,
  onManage,
}: {
  c: Connector;
  place: Place;
  offline: boolean;
  onConnect: () => void;
  onManage: () => void;
}) {
  const off = c.status === "unavailable";
  const waits = offline && !worksOffline(c);
  return (
    <AppTile
      name={c.name}
      mark={<ConnectorMark c={c} {...(place.card ? { size: "xl" } : {})} />}
      place={place}
      line={off ? (c.issue?.note ?? NOT_SWITCHED_ON) : (c.issue?.signInProblem?.text ?? c.what)}
      locked={off}
      problem={!!c.issue?.signInProblem}
      connected={c.status === "on"}
      connect={
        off
          ? null
          : c.status === "on"
            ? { label: `Manage ${c.name}, connected`, title: "Connected", onClick: onManage }
            : {
                label: `Connect ${c.name}`,
                onClick: onConnect,
                disabled: waits,
                ...(waits ? { title: OFFLINE } : {}),
              }
      }
    />
  );
}
