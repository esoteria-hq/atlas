// Add an app (ESO-429; old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsScreen.tsx's Add
// more tab, old Atlas ADR-2156): everything the user can connect now, under one search and a row
// of section keys always in sight. All shows every section under its heading, in the categories'
// order; a section shows its apps alone, under its heading; a search finds apps across every
// section, with All marked, and points to the card of an app it finds already connected. Each tile
// carries Connect in sight. An app this Atlas has switched off shows only to a search, saying why,
// with no key (ESO-530).
import { useId } from "react";
import type { McpPresetView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import { Icon } from "../../components/icon";
import { Empty, Tabs } from "../../components/page";
import { useRovingList } from "../../components/use-roving-list";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { AppTile, CATALOG_GRID, ConnectorMark, MatchLine, OFFLINE } from "./connector-parts";
import { canConnect, NOT_SWITCHED_ON, toAdd, worksOffline } from "./connector-words";
import {
  CATEGORIES,
  type Category,
  categoryForShelf,
  connectorCategory,
  matchesPreset,
  presetCategory,
} from "./connector-categories";
import { HostedMcpTile } from "./HostedMcpCatalog";

/** The section shown: every one, or one category. */
export type SectionPick = Category | "all";

/** The section a link names (a category, or an engine shelf such as "crm"), else All. */
export const sectionOf = (named: string | null | undefined): SectionPick =>
  named && named !== "all" ? categoryForShelf(named) : "all";

/** The categories with something to connect now, in their order, and how many each holds: the
 * section keys and the groups under them read these. */
export function useCategories(list: readonly Connector[], presets: readonly McpPresetView[]) {
  const counts: Record<string, number> = Object.fromEntries(
    CATEGORIES.map((s) => [
      s.id,
      list.filter((c) => canConnect(c) && connectorCategory(c) === s.id).length +
        presets.filter((p) => p.offered && presetCategory(p) === s.id).length,
    ]),
  );
  const stocked = CATEGORIES.filter((s) => (counts[s.id] ?? 0) > 0);
  return { stocked, counts };
}

/** A connected app the search finds: its card's key (`data-connected`) and its name. */
export interface FoundConnected {
  key: string;
  name: string;
}

interface AddAnAppProps {
  list: readonly Connector[];
  /** The apps not connected that the search finds (every one with no search), switched off or
   * not: with no search only those that can be connected are drawn. */
  rows: readonly Connector[];
  find: string;
  onFind: (find: string) => void;
  offline: boolean;
  presets: readonly McpPresetView[];
  /** The hosted catalog couldn't be read: said here, with Try again. */
  catalogFailed: boolean;
  onRetryCatalog: () => void;
  onConnectPreset: (preset: McpPresetView) => void;
  picked: SectionPick;
  onPick: (picked: SectionPick) => void;
  onConnect: (c: Connector) => void;
  /** The connected apps the search finds, each pointed to in Connected. */
  connected: readonly FoundConnected[];
  onShowConnected: (key: string) => void;
}

export function AddAnApp({
  list,
  rows,
  find,
  onFind,
  offline,
  presets,
  catalogFailed,
  onRetryCatalog,
  onConnectPreset,
  picked,
  onPick,
  onConnect,
  connected,
  onShowConnected,
}: AddAnAppProps) {
  const heading = useId();
  const { stocked, counts } = useCategories(list, presets);
  const searching = find.trim() !== "";
  const tiles = searching ? rows : rows.filter(canConnect);
  const foundPresets = presets.filter((p) => (searching ? matchesPreset(p, find) : p.offered));
  // A section that no longer has anything to add shows All, and so does a search, which crosses
  // every section: one with nothing to connect too, where a switched-off app may be found.
  const shown: SectionPick =
    !searching && picked !== "all" && stocked.some((s) => s.id === picked) ? picked : "all";
  const groups = (searching ? CATEGORIES : stocked)
    .filter((s) => shown === "all" || s.id === shown)
    .map((s) => ({
      ...s,
      tiles: tiles.filter((c) => connectorCategory(c) === s.id),
      hosted: foundPresets.filter((p) => presetCategory(p) === s.id),
    }))
    .filter((g) => g.tiles.length + g.hosted.length > 0);
  const found = tiles.length + foundPresets.length;
  // One list the arrows walk as a grid across every section: ↓/↑ by a line, ←/→ by a tile; from
  // rest ↓ enters it.
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({
    fromRest: true,
    columns: true,
  });
  return (
    <section
      aria-labelledby={heading}
      data-ui-anchor="add-more"
      className="@container flex flex-col gap-3.5"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 id={heading} className="m-0 text-row font-medium">
          Add an app
        </h2>
        <SearchBox value={find} onValue={onFind} />
      </div>
      {stocked.length > 0 && (
        <Tabs
          label="Sections"
          look="keys"
          fold={false}
          tabs={[
            { key: "all", label: "All" },
            ...stocked.map((s) => ({ key: s.id, label: s.name, count: counts[s.id] ?? 0 })),
          ]}
          current={shown}
          onPick={(next) => {
            // A section picked during a search shows that section: the search ends.
            if (searching && next !== "all") onFind("");
            onPick(next);
          }}
        />
      )}
      {catalogFailed && (
        <p role="alert" className="m-0 flex items-center gap-2 text-meta text-ink-2">
          More apps could not be read.
          <Button variant="ghost" size="sm" onClick={onRetryCatalog}>
            Try again
          </Button>
        </p>
      )}
      {searching && found > 0 && (
        <MatchLine
          count={found}
          one="app to add matches"
          many="apps to add match"
          find={find}
          end=", across every section."
        />
      )}
      {searching &&
        connected.map((c) => (
          <p key={c.key} className="m-0 flex items-center gap-2 text-meta text-ink-2">
            {c.name} is already connected.
            <Button
              variant="ghost"
              size="sm"
              aria-label={`Show ${c.name} in Connected`}
              onClick={() => onShowConnected(c.key)}
            >
              Show
            </Button>
          </p>
        ))}
      {groups.length ? (
        <div ref={ref} onKeyDown={onKeyDown} onFocus={onFocus} className="flex flex-col gap-5">
          {groups.map((g) => (
            <Group
              key={g.id}
              name={g.name}
              tiles={g.tiles}
              hosted={g.hosted}
              offline={offline}
              onConnect={onConnect}
              onConnectPreset={onConnectPreset}
            />
          ))}
        </div>
      ) : searching ? (
        // An app the search finds connected is said above; nothing to add is no news then.
        !connected.length && <Empty title={`No app called “${find.trim()}”.`} />
      ) : (
        <Empty
          inline
          title={
            // With nothing connected, what is left is switched off: nothing is "connected".
            list.some((c) => !toAdd(c))
              ? "Everything Atlas can read is connected."
              : "Atlas lists nothing to connect yet."
          }
        />
      )}
    </section>
  );
}

/** One section's apps: its heading over its tiles, those that connect first, then by name. */
function Group({
  name,
  tiles,
  hosted,
  offline,
  onConnect,
  onConnectPreset,
}: {
  name: string;
  tiles: readonly Connector[];
  hosted: readonly McpPresetView[];
  offline: boolean;
  onConnect: (c: Connector) => void;
  onConnectPreset: (preset: McpPresetView) => void;
}) {
  const heading = useId();
  type Tile = { kind: "builtin"; connector: Connector } | { kind: "hosted"; preset: McpPresetView };
  const all: Tile[] = [
    ...tiles.map((connector): Tile => ({ kind: "builtin", connector })),
    ...hosted.map((preset): Tile => ({ kind: "hosted", preset })),
  ];
  const locked = (tile: Tile) =>
    tile.kind === "builtin" ? tile.connector.status === "unavailable" : !tile.preset.offered;
  const nameOf = (tile: Tile) => (tile.kind === "builtin" ? tile.connector.name : tile.preset.name);
  all.sort((a, b) => Number(locked(a)) - Number(locked(b)) || nameOf(a).localeCompare(nameOf(b)));
  return (
    <section aria-labelledby={heading} className="flex flex-col gap-2.5">
      <h3 id={heading} className="m-0 text-meta font-medium text-ink-3">
        {name}
      </h3>
      <div className={CATALOG_GRID}>
        {all.map((tile) =>
          tile.kind === "builtin" ? (
            <ConnectorTile
              key={`builtin:${tile.connector.id}`}
              c={tile.connector}
              offline={offline}
              onConnect={() => onConnect(tile.connector)}
            />
          ) : (
            <HostedMcpTile
              key={`hosted:${tile.preset.id}`}
              preset={tile.preset}
              offline={offline}
              onConnect={onConnectPreset}
            />
          ),
        )}
      </div>
    </section>
  );
}

/** An app's tile: its mark and name, its line and Connect, or why it can't be connected here. */
function ConnectorTile({
  c,
  offline,
  onConnect,
}: {
  c: Connector;
  offline: boolean;
  onConnect: () => void;
}) {
  const locked = c.status === "unavailable";
  const waits = offline && !worksOffline(c);
  return (
    <AppTile
      name={c.name}
      mark={<ConnectorMark c={c} />}
      line={locked ? (c.note ?? NOT_SWITCHED_ON) : (c.signInProblem?.text ?? c.what)}
      locked={locked}
      connect={
        locked
          ? null
          : {
              label: `Connect ${c.name}`,
              onClick: onConnect,
              disabled: waits,
              title: waits ? OFFLINE : undefined,
            }
      }
    />
  );
}

/** The one search, at the heading's right end. */
function SearchBox({ value, onValue }: { value: string; onValue: (value: string) => void }) {
  return (
    <SearchField
      value={value}
      onValue={onValue}
      // R50: three words in every state; the tiles name the apps.
      placeholder="Find an app"
      label="Search connectors"
      formAnchor="search"
      type="search"
      search={false}
      className="ml-auto max-w-[340px] flex-[1_1_240px]"
      end={
        value.trim() && (
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Clear search"
            onClick={() => onValue("")}
          >
            <Icon name="x" size="xs" />
          </Button>
        )
      }
    />
  );
}
