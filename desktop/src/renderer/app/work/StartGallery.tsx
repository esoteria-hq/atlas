// `Start something`: the area's starters in a uniform full-width 3-column card grid across every
// Work page, directly below the live work band. Category tabs (`All`, then the area's kinds that
// have a listed starter; none with one kind) and `All N` / `Show fewer` sit in the header row.
// Over 24 listed starters, the `Find` field appears above the grid. Apps live in their own strip
// below `Start something`, never mixed inside the starter cards.
import { useState } from "react";
import type { ArtifactView, SessionListEntry } from "../../../contract/generated";
import { type Connector, connectorId } from "../../api/connectors";
import type { DocSummary } from "../../api/documents";
import { SectionLabel, SKELETON_AFTER_MS, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useShownAfter } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { type Area, type ListedStarter, starterMark } from "./areas";
import { connectorCategory } from "../connectors";
import { lastMadeOf } from "./starter-order";
import type { Subject } from "./starter-subject";
import { StarterSearch, filterStarters } from "./StarterSearch";
import { StarterTile } from "./StarterTile";
import {
  ALL_KINDS,
  allOf,
  GALLERY_NAME,
  MORE_KINDS,
  SECTION,
  SHOW_FEWER,
  TABS_NAME,
} from "./work-words";

/** Past this many listed starters the `Find` field shows. */
export const MANY_STARTERS = 24;
/** The cards shown at rest before `All N` expands the full grid. */
export const CUT_STARTS = 6;
/** Uniform full-width 3-column card grid across every Work page. */
const START_GRID =
  "m-0 grid list-none grid-cols-1 gap-2.5 p-0 min-[640px]:grid-cols-2 min-[960px]:grid-cols-3";

export function StartGallery({
  area,
  starters,
  connectors,
  documents,
  chats = [],
  files = [],
  subjectOf = () => null,
  pinned,
  isNew,
  loading,
  waits,
  onPin,
  onStart,
  onChoose,
}: {
  area: Area;
  starters: readonly ListedStarter[];
  connectors: readonly Connector[];
  documents: readonly DocSummary[];
  /** The user's chats, and every published file: what a start last made. */
  chats?: readonly Pick<SessionListEntry, "id" | "starter">[];
  files?: readonly ArtifactView[];
  subjectOf?: (starterId: string) => Subject | null;
  pinned: readonly string[];
  isNew: (id: string) => boolean;
  loading: boolean;
  waits: boolean;
  onPin: (starter: ListedStarter) => void;
  onStart: (starter: ListedStarter) => void;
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
  const canToggle = found.length > CUT_STARTS;
  const cut = canToggle && !all ? found.slice(0, CUT_STARTS) : found;
  const appOf = (one: ListedStarter): Connector | null => {
    if (one.app) return connectors.find((c) => connectorId(c) === one.app) ?? null;
    if (!one.needs) return null;
    const ofKindApps = connectors.filter((c) => connectorCategory(c) === one.needs);
    return (
      ofKindApps.find((c) => c.status === "on") ??
      ofKindApps.find((c) => c.name === one.needsName) ??
      null
    );
  };
  const connect = (one: ListedStarter) =>
    navigator.go(
      "connectors",
      one.app ? { id: one.app } : one.needs ? { tab: one.needs } : undefined,
    );
  const press = (one: ListedStarter) => (one.whole && !one.acts ? onStart(one) : onChoose(one));
  const pickKind = (next: string) => {
    setKind(next);
    setAll(false);
  };
  return (
    <section aria-label={SECTION.start} data-start-gallery="" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <SectionLabel as="h2" count={found.length}>
          {SECTION.start}
        </SectionLabel>
        {(tabs.length > 0 || canToggle) && (
          <div className="flex flex-wrap items-center gap-2">
            {tabs.length > 0 && (
              <Tabs
                tabs={tabs}
                current={shownKind}
                onPick={pickKind}
                label={TABS_NAME}
                moreLabel={MORE_KINDS}
                fold={false}
                snug
              />
            )}
            {canToggle && (
              <Button type="button" variant="ghost" size="sm" onClick={() => setAll((was) => !was)}>
                {all ? SHOW_FEWER : allOf(found.length)}
              </Button>
            )}
          </div>
        )}
      </div>
      {many && <StarterSearch value={find} onValue={setFind} />}
      <ul className={START_GRID} aria-label={GALLERY_NAME} tabIndex={-1}>
        {cut.map((one) => (
          <StarterTile
            key={one.id}
            starter={one}
            mark={starterMark(area, one)}
            pinned={pinned.includes(one.id)}
            isNew={isNew(one.id)}
            app={appOf(one)}
            made={lastMadeOf(one.id, chats, documents, files)}
            subject={subjectOf(one.id)}
            waits={waits}
            onStart={() => press(one)}
            onConnect={() => connect(one)}
            onPin={() => onPin(one)}
          />
        ))}
      </ul>
    </section>
  );
}

/** Until `skill.list` answers: six card slots breathing after 300 ms. */
function LoadingStarts() {
  const shown = useShownAfter(SKELETON_AFTER_MS);
  return (
    <ul aria-busy="true" aria-label={SECTION.start} data-skeleton="" className={START_GRID}>
      {shown &&
        [0, 1, 2, 3, 4, 5].map((row) => (
          <li key={row}>
            <span className="block h-[72px] animate-skeleton rounded-[10px] bg-paper-3 motion-reduce:animate-none" />
          </li>
        ))}
    </ul>
  );
}
