// `Start something` (FIX-SPEC-AREAS 4.3, 5 item 7, A-R9 to A-R12): the area's starters as tiles in
// Make's grid. R24's segmented control above them (`All`, then the area's kinds that have a listed
// starter; none with one kind). Order: pinned, new, used, table; one that needs an app comes last.
// Then up to three connect tiles. Over 24 listed starters, the `Find` field over the tabs, three rows
// of tiles and `All N` at the label's right end. The page orders the starters (starter-order.ts). Until `skill.list` answers, one row of breathing
// cells. A whole starter that only reads starts on the press; an unfinished one, or one that acts in
// another app, goes into the box (S-6).
import { type ReactNode, useState } from "react";
import type { ArtifactView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import type { DocSummary } from "../../api/documents";
import { SectionLabel, SKELETON_AFTER_MS, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useShownAfter } from "../../lib/timers";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { type Area, type ListedStarter, starterMark } from "./areas";
import { connectorCategory } from "../connectors";
import { ConnectTile, connectTilesFor } from "./ConnectTile";
import type { StartedHere } from "./started-here";
import { lastMadeOf } from "./starter-order";
import type { Subject } from "./starter-subject";
import { StarterSearch, filterStarters } from "./StarterSearch";
import { StarterTile } from "./StarterTile";
import { ALL_KINDS, allOf, GALLERY_NAME, MORE_KINDS, SECTION, TABS_NAME } from "./work-words";

/** Make's grid: 200 px columns that fill the wide frame (3 at 840, 4 at 1280, 5 at 1440). */
export const GRID = "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4 p-0";

/** A cover's edge at rest: Make's own (`COVER_AT_REST`, app/make/PieceTile.tsx), which Make's page
 * folder does not export and this pass may not change. */
export const COVER_AT_REST = "shadow-(--shadow-card)";

/** Past this many listed starters the `Find` field shows and the grid holds three rows. */
export const MANY_STARTERS = 24;
/** The rows the grid holds when it is cut. */
const CUT_ROWS = 3;
/** No app the board invites: one set for every render, so React's compiler can memoize. */
const NONE_INVITED: ReadonlySet<string> = new Set();

export function StartGallery({
  area,
  starters,
  connectors,
  invitedOnBoard = NONE_INVITED,
  documents,
  started = [],
  files = [],
  subjectOf = () => null,
  pinned,
  isNew,
  loading,
  waits,
  columns,
  onPin,
  onStart,
  onChoose,
}: {
  area: Area;
  /** The area's listed starters, in gallery order (`orderStarters`). */
  starters: readonly ListedStarter[];
  connectors: readonly Connector[];
  /** The apps the board already invites the user to connect: no connect tile repeats them. */
  invitedOnBoard?: ReadonlySet<string>;
  documents: readonly DocSummary[];
  /** The starts made on this page, and every published file: what a start last made (V-R5). */
  started?: readonly StartedHere[];
  files?: readonly ArtifactView[];
  /** A start's true subject today (starter-subject.ts). */
  subjectOf?: (starterId: string) => Subject | null;
  pinned: readonly string[];
  isNew: (id: string) => boolean;
  /** `skill.list` has not answered yet. */
  loading: boolean;
  /** Atlas can't be reached, or its model is off. */
  waits: boolean;
  columns: number;
  onPin: (starter: ListedStarter) => void;
  /** A whole starter that only reads: start it. */
  onStart: (starter: ListedStarter) => void;
  /** An unfinished starter, or one that acts in another app: into the box. */
  onChoose: (starter: ListedStarter) => void;
}) {
  const navigator = useNavigator();
  const [kind, setKind] = useState("all");
  const [find, setFind] = useState("");
  const [all, setAll] = useState(false);
  if (loading) return <LoadingStarts />;
  if (!starters.length) return null;
  const kinds = area.kinds.filter((k) => starters.some((one) => one.kind === k.id));
  const tabs =
    kinds.length > 1
      ? [{ key: "all", label: ALL_KINDS }, ...kinds.map((k) => ({ key: k.id, label: k.word }))]
      : [];
  const shownKind = tabs.some((tab) => tab.key === kind) ? kind : "all";
  const many = starters.length > MANY_STARTERS;
  const ofKind = shownKind === "all" ? starters : starters.filter((one) => one.kind === shownKind);
  const found = many ? filterStarters(ofKind, find) : ofKind;
  const cut = many && !all ? found.slice(0, CUT_ROWS * columns) : found;
  const connects = connectTilesFor(area, starters, connectors, invitedOnBoard);
  // The one app a start works through (its 40 px mark leads the tile, V-R5), or the app it waits on.
  // The app a start works through or waits on (V-R5): its named app; else, for one that needs a
  // kind of app, the connected one of that kind, or the one it waits on.
  const appOf = (one: ListedStarter): Connector | null => {
    if (one.app) return connectors.find((c) => (c.connector ?? c.id) === one.app) ?? null;
    if (!one.needs) return null;
    const ofKind = connectors.filter((c) => connectorCategory(c) === one.needs);
    return (
      ofKind.find((c) => c.status === "on") ?? ofKind.find((c) => c.name === one.needsName) ?? null
    );
  };
  const connect = (one: ListedStarter) =>
    navigator.go("connectors", one.app ? { id: one.app } : { tab: one.needs });
  const press = (one: ListedStarter) => (one.whole && !one.acts ? onStart(one) : onChoose(one));
  const more: ReactNode =
    many && found.length > cut.length ? (
      <Button type="button" variant="ghost" size="sm" onClick={() => setAll(true)}>
        {allOf(found.length)}
      </Button>
    ) : undefined;
  return (
    <section aria-label={SECTION.start} data-start-gallery="" className="flex flex-col gap-3">
      <SectionLabel as="h2" after={more}>
        {SECTION.start}
      </SectionLabel>
      {many && <StarterSearch value={find} onValue={setFind} />}
      {tabs.length > 0 && (
        <Tabs
          tabs={tabs}
          current={shownKind}
          onPick={setKind}
          label={TABS_NAME}
          moreLabel={MORE_KINDS}
          // Every kind an area has, four at most, so nothing hides behind `More`.
          fold={false}
        />
      )}
      {/* All N by the pointer leaves focus here, never on a key (S-72 ruling 1). */}
      <ul className={GRID} aria-label={GALLERY_NAME} tabIndex={-1}>
        {cut.map((one) => (
          <StarterTile
            key={one.id}
            starter={one}
            mark={starterMark(area, one)}
            pinned={pinned.includes(one.id)}
            isNew={isNew(one.id)}
            app={appOf(one)}
            made={lastMadeOf(one.id, started, documents, files)}
            subject={subjectOf(one.id)}
            waits={waits}
            onStart={() => press(one)}
            onConnect={() => connect(one)}
            onPin={() => onPin(one)}
          />
        ))}
        {connects.map(({ app }) => (
          <ConnectTile
            key={app.id}
            app={app}
            onOpen={() => navigator.go("connectors", { id: app.connector ?? app.id })}
          />
        ))}
      </ul>
    </section>
  );
}

/** Until `skill.list` answers: one row of 144 px cells, a key's height, as many as the row holds,
 * breathing, after 300 ms (DESIGN-ROUND-START-TILES 7.2, 8.3 H6). */
function LoadingStarts() {
  const shown = useShownAfter(SKELETON_AFTER_MS);
  return (
    <ul
      aria-busy="true"
      aria-label={SECTION.start}
      data-skeleton=""
      // One row at every width: four cells at 1280, three at 840, never one alone on a second row
      // (8.3 H6).
      className={cn(GRID, "h-36 grid-rows-[144px] auto-rows-[0px] overflow-hidden")}
    >
      {shown &&
        [0, 1, 2, 3].map((cell) => (
          <li key={cell}>
            <span className="block h-36 animate-skeleton rounded-[10px] bg-paper-3 motion-reduce:animate-none" />
          </li>
        ))}
    </ul>
  );
}
