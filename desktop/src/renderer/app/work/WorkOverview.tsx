// The Work page, opened by the rail's Work row: the four business areas side by side, each a place
// with its one live fact, what waits on the user there and what can be started (AreaTile). They
// and the page's box are one thing: a start under the pointer says its words in the box,
// one that needs the rest of its words waits there, and what is typed lights the starts it names
// and opens the area it is about. Between them, Make's four in one line. Every count is the area
// page's own (`useAreas`). States as an area page's: only a failed read of what needs the user
// errors the page, the first run asks for email, out of reach the box and the starts wait.
import { type CSSProperties, type KeyboardEvent, useRef, useState } from "react";
import { useModelOff } from "../../api/health";
import { isNews, type Need, useNeeds } from "../../api/needs";
import { connectorsAt } from "./connect-at";
import { Icon } from "../../components/icon";
import { Page, ReadFailed } from "../../components/page";
import { Plate } from "../../components/plate";
import { Walk } from "../../components/walk";
import { nextFrame } from "../../lib/timers";
import { useRoom } from "../../lib/use-room";
import { useNavigator } from "../../store/nav";
import { useKeysWait, useReachNow } from "../../store/reach";
import { ConnectMail, useConnectFirstRun } from "../home";
import { KIND_MARK, MAKE_PROMPTS, StartCard } from "../make";
import { startSession, useChatStores } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { boxWith, useKeptBox } from "./AreaBox";
import { type AreaId, areaById, BUSINESS, type ListedStarter } from "./areas";
import { AreaTile } from "./AreaTile";
import { openBox } from "../../store/atlas-box";
import { laneFollows } from "./lane-keys";
import { areaCalled, matchStarts } from "./match-starts";
import { useAreas } from "./use-area";
import { areaStatus, FIRST_RUN, openArea, starterPlaceholder, WORK } from "./work-words";
import { EMPTY_WORK_BOX, WorkBox } from "./WorkBox";
import "./work.css";

const IDS = BUSINESS.map((area) => area.id);
/** What a tile has over its rows, and in a short window. */
const HEAD_PX = 150;
const SHORT_HEAD_PX = 82;
const ROW_PX = 36;
const MOST_ROWS = 7;
/** No tile stands taller than this, however tall the window. */
const TALLEST_PX = 560;
/** Under this the tiles take their short form. */
const SHORT_PX = HEAD_PX + 4 * ROW_PX;
/** Make's one line, and the space over it. */
const LINE_PX = 76;
/** Make standing as its pieces: its name, theirs, and the space over it; then the pieces. */
const SHELF_PX = 32 + 44 + 44;
const LEAST_ART_PX = 104;
const MOST_ART_PX = 272;
/** The room where nothing can be measured: a window of 900. */
const HEIGHT_UNKNOWN = 640;

interface Sizes {
  readonly short: boolean;
  /** Rows under a tile's fact. */
  readonly rows: number;
  /** How tall Make's pieces stand; null where it is one line. */
  readonly art: number | null;
}

/** How `height` is shared between the tiles and Make under them: rows first, then Make's pieces. */
export function sizesIn(height: number): Sizes {
  const line = height - LINE_PX;
  if (line < SHORT_PX)
    return {
      short: true,
      rows: Math.max(2, Math.min(3, Math.floor((line - SHORT_HEAD_PX) / ROW_PX))),
      art: null,
    };
  const spare = height - SHELF_PX - (SHORT_PX + ROW_PX);
  const art = spare >= LEAST_ART_PX ? Math.min(MOST_ART_PX, spare) : null;
  const tile = Math.min(TALLEST_PX, art === null ? line : height - SHELF_PX - art);
  const rows = Math.min(MOST_ROWS, Math.floor((tile - HEAD_PX) / ROW_PX));
  return { short: false, rows, art };
}

function sized(name: `--${string}`, px: number): CSSProperties {
  const style: CSSProperties & Record<`--${string}`, string> = { [name]: `${px}px` };
  return style;
}

const NONE_FOUND: ReadonlyMap<string, number> = new Map();

export function WorkOverview() {
  useScreenMeta({ crumbs: [[WORK.title]] });
  const navigator = useNavigator();
  const { chat } = useChatStores();
  const needsRead = useNeeds();
  const { views, counted } = useAreas(IDS);
  const firstRun = useConnectFirstRun();
  const offline = useReachNow() === "offline";
  const modelOff = useModelOff();
  const keysWait = useKeysWait();
  const disabled = offline || modelOff;
  const [box, setBox] = useKeptBox("ask:work", EMPTY_WORK_BOX);
  const [hint, setHint] = useState<string | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const tiles = useRef<HTMLDivElement>(null);
  const height = useRoom(tiles, 1, HEIGHT_UNKNOWN);
  const { short, rows, art } = sizesIn(height);

  if (needsRead.failed)
    return (
      <Page title={WORK.title} measure="walk">
        <ReadFailed what={WORK.failed} busy={needsRead.busy} onRetry={needsRead.retry} />
      </Page>
    );
  const waiting = {
    stops: views.reduce((sum, view) => sum + view.stopped.length, 0),
    all: views.reduce((sum, view) => sum + view.needs.length, 0),
    news: views.reduce((sum, view) => sum + view.needs.filter(isNews).length, 0),
  };
  const did = views.reduce((sum, view) => sum + view.actsThisWeek, 0);
  const status = counted ? areaStatus(waiting, did) : null;
  // A start in the box already says what the words are for.
  const found = views.map((view) =>
    box.starter ? NONE_FOUND : matchStarts(view.starters, box.words),
  );
  const called = box.starter
    ? BUSINESS.findIndex((area) => area.id === box.area)
    : areaCalled(BUSINESS, found, box.words);

  const openNeed = (need: Need) =>
    need.from === "approval"
      ? navigator.go("approvals", { tab: need.part.card.id })
      : navigator.go("approvals", { id: need.work.id });
  const start = (area: AreaId, starter: ListedStarter) => {
    if (!starter.canRun) return navigator.go("connectors", connectorsAt(starter));
    if (starter.whole && !starter.acts) {
      startSession(chat, navigator, starter.say, { from: { area, starter: starter.id } });
      return;
    }
    setBox({ ...boxWith(starter), area });
    setHint(null);
    openBox();
    nextFrame(() => {
      const el = field.current;
      el?.focus({ preventScroll: true });
      el?.setSelectionRange(el.value.length, el.value.length);
    });
  };
  /** Up from the box: to the start the words name, else to the first area's door. */
  const intoTiles = (): boolean => {
    const cards = [...(tiles.current?.querySelectorAll<HTMLElement>("[data-work-card]") ?? [])];
    const card = cards[Math.max(0, called)];
    const named = called >= 0 && (found[called]?.size ?? 0) > 0;
    const to = card?.querySelector<HTMLElement>(named ? "[data-work-start]" : "[data-work-door]");
    to?.focus({ preventScroll: true });
    return !!to;
  };
  return (
    <Page
      measure="walk"
      className="work-page"
      title={WORK.title}
      about={status ?? <span className="sr-only">{WORK.about}</span>}
    >
      {firstRun && (
        <div
          data-first-run=""
          className="flex flex-none flex-wrap items-center justify-between gap-3 rounded-paper bg-paper-2 px-4 py-3 shadow-(--shadow-line)"
        >
          <p className="m-0 text-body text-ink-2">{FIRST_RUN}</p>
          <ConnectMail />
        </div>
      )}
      <Walk label={WORK.areas}>
        <div
          ref={tiles}
          data-short={short || undefined}
          onKeyDown={acrossTiles}
          onFocus={laneFollows}
          className="work-tiles"
        >
          <div className="work-row">
            {BUSINESS.map((area, i) => {
              const view = views[i];
              return view ? (
                <AreaTile
                  key={area.id}
                  area={area}
                  view={view}
                  counted={counted}
                  held={disabled || keysWait}
                  rows={rows}
                  short={short}
                  found={found[i] ?? NONE_FOUND}
                  called={i === called}
                  onNeed={openNeed}
                  onStart={(starter) => start(area.id, starter)}
                  onHint={(starter) =>
                    setHint(
                      starter && (starter.whole ? starter.say : starterPlaceholder(starter.say)),
                    )
                  }
                />
              ) : null;
            })}
          </div>
          <MakeStarts
            art={art}
            waits={disabled || keysWait}
            onHint={(words) => setHint(words && `Make ${words}`)}
          />
        </div>
      </Walk>
      <WorkBox
        box={box}
        onBox={setBox}
        hint={hint}
        disabled={disabled}
        fieldRef={field}
        onUp={intoTiles}
      />
    </Page>
  );
}

/** Left and right go to the next area, to whatever stands level with where the user is. */
function acrossTiles(event: KeyboardEvent<HTMLDivElement>) {
  const by = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
  if (!by || event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
  const at = event.target instanceof HTMLElement ? event.target : null;
  const cards = [...event.currentTarget.querySelectorAll<HTMLElement>("[data-work-card]")];
  const next = cards[cards.findIndex((card) => card.contains(at)) + by];
  if (!at || !next) return;
  event.preventDefault();
  const door = next.querySelector<HTMLElement>("[data-work-door]");
  if (at.hasAttribute("data-work-door")) return door?.focus();
  const level = (row: HTMLElement) =>
    Math.abs(row.getBoundingClientRect().top - at.getBoundingClientRect().top);
  const [nearest] = [
    ...next.querySelectorAll<HTMLElement>("[data-roving]:not([data-work-door])"),
  ].sort((a, b) => level(a) - level(b));
  (nearest ?? door)?.focus();
}

/** Make's way in, and four things to ask for: standing as what they would be where there is height
 * for it, else in one line. What was made is the Library's. */
function MakeStarts({
  art,
  waits,
  onHint,
}: {
  art: number | null;
  waits: boolean;
  onHint: (words: string | null) => void;
}) {
  const make = areaById("make");
  const navigator = useNavigator();
  const { chat } = useChatStores();
  if (!make) return null;
  const start = (words: string) => {
    if (waits) return;
    startSession(chat, navigator, `Make ${words}`, { from: { area: "make", starter: null } });
  };
  const way = (
    <button
      type="button"
      data-raw="word"
      aria-label={openArea(make)}
      title={WORK.makeAbout}
      onClick={() => navigator.go("make")}
      className="mr-3 inline-flex items-center gap-1 rounded-[6px] text-meta font-medium text-ink"
    >
      {make.label}
      <Icon name="right" size="xs" className="text-ink-3" />
    </button>
  );
  if (art !== null)
    return (
      <section
        aria-label={make.label}
        data-work-make=""
        className="work-make"
        style={sized("--art", art)}
      >
        {way}
        <ul className="m-0 flex list-none gap-5 p-0">
          {MAKE_PROMPTS.map((prompt) => (
            <StartCard
              key={prompt.label}
              prompt={prompt}
              waits={waits}
              onStart={() => start(prompt.words)}
              onHint={onHint}
            />
          ))}
        </ul>
      </section>
    );
  return (
    <section
      aria-label={make.label}
      data-work-make=""
      className="work-make flex flex-wrap items-center gap-1"
    >
      {way}
      {MAKE_PROMPTS.map((prompt) => (
        <button
          key={prompt.label}
          type="button"
          data-raw="tile"
          aria-label={prompt.label}
          aria-disabled={waits || undefined}
          onClick={() => start(prompt.words)}
          onPointerEnter={() => onHint(prompt.words)}
          onPointerLeave={() => onHint(null)}
          className="flex h-11 items-center gap-2.5 rounded-[10px] pr-4 pl-1.5 text-left text-meta font-medium text-ink-2 transition-colors hover:bg-paper hover:text-ink"
        >
          <Plate icon={KIND_MARK[prompt.kind]} size="s" />
          {prompt.short}
        </button>
      ))}
    </section>
  );
}
