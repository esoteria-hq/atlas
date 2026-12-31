// `Start something`: everything Atlas can begin in this area, on one stretch of the lane, in short
// columns by kind with what the user pinned before them. Nothing is folded away: there is room for
// all of it. A start under the pointer says its words in the page's box, and what is typed
// there lights the starts it names. Over 24 listed starters a `Find` field stands by the name.
// Apps live in their own stretch, never mixed inside the starters.
import { useRef, useState } from "react";
import type { ArtifactView, SessionListEntry } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import type { DocSummary } from "../../api/documents";
import { SKELETON_AFTER_MS } from "../../components/page";
import { WalkGroup } from "../../components/walk";
import { useShownAfter } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { type Area, type ListedStarter, starterMark } from "./areas";
import { appOfStart, connectorsAt } from "./connect-at";
import { lastMadeOf } from "./starter-order";
import type { Subject } from "./starter-subject";
import { StarterSearch, filterStarters } from "./StarterSearch";
import { StarterTile } from "./StarterTile";
import { useRoom } from "../../lib/use-room";
import { cn } from "../../lib/utils";
import { GALLERY_NAME, PINNED, SECTION } from "./work-words";

/** Past this many listed starters the `Find` field shows. */
export const MANY_STARTERS = 24;
const START_PX = 56;
/** One that also says what it would ask, and the height from which there is room for all of them
 * to. */
const SAYS_PX = 80;
const SAYS_FROM = 880;
/** A kind's name and the space over it. */
const NAME_PX = 40;
/** The height where nothing can be measured: a window of 900. */
const HEIGHT_UNKNOWN = 460;

interface Column {
  readonly key: string;
  readonly name: string | null;
  readonly starts: readonly ListedStarter[];
}

/** `kinds` set out in columns no taller than `height`: each starts under the one before it while
 * all of it fits there, and one taller than a column runs on into the next. */
export function columnsOf(
  kinds: readonly Column[],
  height: number,
  each: number = START_PX,
): Column[][] {
  const most = Math.max(1, Math.floor((height - NAME_PX) / each));
  const columns: Column[][] = [];
  let left = 0;
  for (const kind of kinds)
    for (let from = 0; from < kind.starts.length; from += most) {
      const starts = kind.starts.slice(from, from + most);
      const tall = NAME_PX + starts.length * each;
      const part = { key: `${kind.key}:${from}`, name: from === 0 ? kind.name : null, starts };
      const last = columns.at(-1);
      if (last && tall <= left) last.push(part);
      else {
        columns.push([part]);
        left = height;
      }
      left -= tall;
    }
  return columns;
}

const NONE: ReadonlyMap<string, number> = new Map();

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
  found = NONE,
  onHint,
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
  /** The starts that the words in the box name. */
  found?: ReadonlyMap<string, number>;
  /** The start under the pointer, whose words the box says. */
  onHint?: (starter: ListedStarter | null) => void;
  onPin: (starter: ListedStarter) => void;
  onStart: (starter: ListedStarter) => void;
  onChoose: (starter: ListedStarter) => void;
}) {
  const navigator = useNavigator();
  const [find, setFind] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const height = useRoom(box, 1, HEIGHT_UNKNOWN);
  if (loading) return <LoadingStarts />;
  if (!starters.length) return null;
  const many = starters.length > MANY_STARTERS;
  const listed = many ? filterStarters(starters, find) : starters;
  const free = listed.filter((one) => !pinned.includes(one.id));
  const known = new Set(area.kinds.map((kind) => kind.id));
  const kinds = [
    { key: "pinned", name: PINNED, starts: listed.filter((one) => pinned.includes(one.id)) },
    ...area.kinds.map((kind) => ({
      key: kind.id,
      name: kind.word,
      starts: free.filter((one) => one.kind === kind.id),
    })),
    { key: "other", name: null, starts: free.filter((one) => !known.has(one.kind)) },
  ].filter((kind) => kind.starts.length > 0);
  const says = height >= SAYS_FROM;
  // One kind says nothing the starts don't.
  const columns = columnsOf(
    kinds.length > 1 ? kinds : kinds.map((kind) => ({ ...kind, name: null })),
    height,
    says ? SAYS_PX : START_PX,
  );
  const connect = (one: ListedStarter) => navigator.go("connectors", connectorsAt(one));
  const press = (one: ListedStarter) => (one.whole && !one.acts ? onStart(one) : onChoose(one));
  return (
    <div data-start-gallery="" data-whole="" className="contents">
      <WalkGroup
        name={SECTION.start}
        keys={many && <StarterSearch value={find} onValue={setFind} />}
      >
        <div
          ref={box}
          role="group"
          aria-label={GALLERY_NAME}
          tabIndex={-1}
          className="-ml-2 flex min-h-0 flex-1 gap-2"
        >
          {columns.map((column) => (
            <div
              key={column[0]?.key}
              data-walk-item=""
              data-unpiled=""
              data-walk-name={column
                .map((kind) => kind.name)
                .filter(Boolean)
                .join(", ")}
              className={cn("flex flex-none flex-col", says ? "w-[340px]" : "w-[248px]")}
            >
              {column.map((kind) => (
                <section key={kind.key} aria-label={kind.name ?? undefined} className="flex-none">
                  {kind.name ? (
                    <h3 className="m-0 flex h-7 items-start px-2 text-faint font-normal text-ink-3 [section:not(:first-child)>&]:mt-3">
                      {kind.name}
                    </h3>
                  ) : (
                    // A kind that runs on stands level with where it began.
                    kinds.length > 1 && <div className="h-7" />
                  )}
                  <ul className="m-0 list-none p-0">
                    {kind.starts.map((one) => (
                      <StarterTile
                        key={one.id}
                        starter={one}
                        mark={starterMark(area, one)}
                        pinned={pinned.includes(one.id)}
                        isNew={isNew(one.id)}
                        app={appOfStart(one, connectors)}
                        made={lastMadeOf(one.id, chats, documents, files)}
                        subject={subjectOf(one.id)}
                        waits={waits}
                        says={says}
                        dim={found.size > 0 && !found.has(one.id)}
                        onHint={(on) => onHint?.(on ? one : null)}
                        onStart={() => press(one)}
                        onConnect={() => connect(one)}
                        onPin={() => onPin(one)}
                      />
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          ))}
        </div>
      </WalkGroup>
    </div>
  );
}

/** Until `skill.list` answers: six starts breathing after 300 ms. */
function LoadingStarts() {
  const shown = useShownAfter(SKELETON_AFTER_MS);
  return (
    <ul
      aria-busy="true"
      aria-label={SECTION.start}
      data-skeleton=""
      className="m-0 mt-11 flex w-[232px] flex-none list-none flex-col gap-4 p-0"
    >
      {shown &&
        [0, 1, 2, 3, 4, 5].map((row) => (
          <li key={row}>
            <span className="block size-10 animate-skeleton rounded-[10px] bg-paper-3 motion-reduce:animate-none" />
          </li>
        ))}
    </ul>
  );
}
