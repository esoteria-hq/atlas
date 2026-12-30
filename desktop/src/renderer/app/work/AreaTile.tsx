// One area on the Work page: its place, its name and one live fact, what waits on the user there,
// and what can be started. The whole tile is its door. It opens a little under the hand
// (work.css), a row of it opens that thing, and a start begins from here: at once when its words
// are whole, else in the page's box. The words in the box light the starts they name.
import { useStore } from "@nanostores/react";
import { useConnectors } from "../../api/connectors";
import { isNews, type Need } from "../../api/needs";
import { needWords } from "../../api/needs";
import { Icon } from "../../components/icon";
import { lightOfIcon } from "../../components/icon-light";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { useChatStores } from "../session";
import { type Area, type ListedStarter, starterMark } from "./areas";
import { useAreaFigure } from "./area-figure";
import { AppMark } from "./board";
import { RunningBar, runningTitle, useWorking } from "./board/RunningBar";
import { appOfStart } from "./connect-at";
import { matchedFirst } from "./match-starts";
import { NeedMark } from "./NeedMark";
import { quoted } from "./next-moves";
import type { AreaView } from "./use-area";
import { useStartOrder } from "./use-start-order";
import { waitingWords } from "../needs/NeedsLine";
import { AREA_SUBTITLE, needsApp, openArea } from "./work-words";

/** The most rows a tile has under its fact, what waits before what can be started. */
const MOST_NEEDS = 3;
const MOST_STARTS = 4;

const ROW =
  "pointer-events-auto relative flex w-full items-center gap-2.5 rounded-[10px] px-2 text-left text-meta transition-colors duration-(--dur-tap) -outline-offset-2 hover:bg-paper-3 focus-visible:bg-paper-3";

export function AreaTile({
  area,
  view,
  counted,
  held,
  rows,
  short,
  found,
  called,
  onNeed,
  onStart,
  onHint,
}: {
  area: Area;
  view: AreaView;
  /** What the area counts is read, so its numbers are true. */
  counted: boolean;
  /** Nothing can be started now. */
  held: boolean;
  /** How many rows there is room for under its fact. */
  rows: number;
  /** A short window: its fact beside its name, and less of all of it. */
  short: boolean;
  /** Its starts that the words in the box name. */
  found: ReadonlyMap<string, number>;
  /** The words are about this area more than the others. */
  called: boolean;
  onNeed: (need: Need) => void;
  onStart: (starter: ListedStarter) => void;
  onHint: (starter: ListedStarter | null) => void;
}) {
  const navigator = useNavigator();
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLElement>({ inPageOrder: true });
  const chats = useStore(useChatStores().sessions.$sessions).sessions.filter(
    (chat) => chat.area === area.id,
  );
  const { working, progress } = useWorking(chats.map((chat) => chat.id));
  const running = chats.find((chat) => working.has(chat.id));
  const figure = useAreaFigure(area.id);
  const needs = counted ? view.needs : [];
  const waits = waitingWords({
    stops: view.stopped.length,
    all: needs.length,
    news: needs.filter(isNews).length,
  });
  // In a short window a chat at work stands in the place of what waits, which its count still says.
  const shown = needs.slice(0, short ? (running ? 0 : 1) : Math.min(MOST_NEEDS, rows - 2));
  const { ordered } = useStartOrder(area, view.starters);
  // A chat at work takes a row's room.
  const left = Math.max(1, rows - shown.length - (running ? 1 : 0));
  const starts = matchedFirst(ordered, found).slice(0, Math.min(MOST_STARTS, left));
  return (
    <article
      ref={ref}
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      aria-label={area.label}
      data-work-card={area.id}
      data-called={called || undefined}
      data-walk-item=""
      data-walk-stop={area.label}
      data-walk-name={area.label}
      className="work-tile leaf"
    >
      <button
        type="button"
        data-raw="tile"
        {...ROVING_ROW}
        data-work-door=""
        aria-label={openArea(area)}
        onClick={() => navigator.go(area.id)}
        className="absolute inset-0 rounded-[16px] -outline-offset-2"
      />
      <div className="pointer-events-none relative flex min-h-0 flex-1 flex-col px-4 pt-4 pb-3">
        <div className="flex flex-none items-center gap-1.5">
          <h2 className="m-0 text-title font-medium text-ink">{area.label}</h2>
          <span aria-hidden="true" data-door="" className="work-tile-end flex text-ink-3">
            <Icon name="right" size="s" />
          </span>
          {short && figure && (
            <span data-work-figure="" className="ml-auto truncate text-title text-ink">
              {figure.value}
              <span className="sr-only"> {figure.word}</span>
            </span>
          )}
        </div>
        {short ? (
          <span className="sr-only">{AREA_SUBTITLE[area.id]}</span>
        ) : (
          <div className="work-tile-words mt-1 h-[52px] flex-none">
            {figure ? (
              <>
                <span className="sr-only">{AREA_SUBTITLE[area.id]}</span>
                <p data-work-figure="" className="m-0 flex min-w-0 flex-col">
                  <span className="truncate font-display text-page-narrow leading-[1.15] text-ink">
                    {figure.value}
                  </span>
                  <span className="truncate text-meta text-ink-3">{figure.word}</span>
                </p>
              </>
            ) : (
              <p className="m-0 text-meta text-ink-3">{AREA_SUBTITLE[area.id]}</p>
            )}
          </div>
        )}
        {running && (
          <span className={cn("pointer-events-auto flex-none", short ? "mt-1.5" : "mt-3")}>
            <RunningBar
              inset
              title={runningTitle(running)}
              progress={progress.get(running.id) ?? null}
              onOpen={() => navigator.go("session", { id: running.id })}
            />
          </span>
        )}
        {needs.length > 0 && (
          <section
            aria-label={`${area.label}, ${waits}`}
            className={cn("flex-none", short ? "mt-2" : "mt-3")}
          >
            <button
              type="button"
              data-raw="chip"
              data-work-count={needs.length}
              data-light="amber"
              {...ROVING_ROW}
              onClick={() => navigator.go(area.id)}
              className="move-chip pointer-events-auto"
            >
              {waits}
              <Icon name="right" size="xs" />
            </button>
            <ul className={cn("-mx-2 mb-0 list-none p-0", short ? "mt-0.5" : "mt-1.5")}>
              {shown.map((need) => (
                <NeedLine key={need.key} need={need} onOpen={() => onNeed(need)} />
              ))}
            </ul>
          </section>
        )}
        <ul
          aria-label={`Start in ${area.label}`}
          className={cn(
            "-mx-2 mb-0 flex-none list-none p-0",
            shown.length > 0 && !short ? "mt-2" : shown.length > 0 ? "mt-0" : "mt-2",
          )}
        >
          {starts.map((one) => (
            <StartLine
              key={one.id}
              area={area}
              starter={one}
              dim={found.size > 0 ? !found.has(one.id) : false}
              waits={held}
              onStart={() => onStart(one)}
              onHint={(on) => onHint(on ? one : null)}
            />
          ))}
        </ul>
      </div>
    </article>
  );
}

/** One thing waiting: its app, its words; it opens on Needs you. */
function NeedLine({ need, onOpen }: { need: Need; onOpen: () => void }) {
  const { title, short, line } = needWords(need);
  return (
    <li>
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        data-work-need={need.key}
        aria-label={title}
        aria-description={
          [line, need.stops ? "Atlas is stopped on this" : null].filter(Boolean).join(", ") ||
          undefined
        }
        title={title}
        onClick={onOpen}
        className={cn(ROW, "h-9 text-ink")}
      >
        <span className="flex size-[18px] flex-none items-center justify-center">
          <NeedMark need={need} />
        </span>
        <span className="min-w-0 flex-1 truncate">{short}</span>
        <End />
      </button>
    </li>
  );
}

function StartLine({
  area,
  starter,
  dim,
  waits,
  onStart,
  onHint,
}: {
  area: Area;
  starter: ListedStarter;
  dim: boolean;
  waits: boolean;
  onStart: () => void;
  onHint: (on: boolean) => void;
}) {
  const mark = starterMark(area, starter);
  const needs = starter.canRun ? null : needsApp(starter.needsName ?? "");
  const connectors = useConnectors().data?.connectors ?? [];
  const app = needs ? appOfStart(starter, connectors) : null;
  return (
    <li className="flex-none">
      <button
        type="button"
        data-raw="row"
        {...ROVING_ROW}
        data-work-start=""
        aria-label={starter.title}
        aria-description={[quoted(starter), needs].filter(Boolean).join(", ")}
        aria-disabled={waits || undefined}
        onClick={() => {
          if (!waits) onStart();
        }}
        onPointerEnter={() => onHint(true)}
        onPointerLeave={() => onHint(false)}
        onFocus={() => onHint(true)}
        onBlur={() => onHint(false)}
        className={cn(
          ROW,
          "h-9 text-ink-2 hover:text-ink focus-visible:text-ink",
          dim && "opacity-45",
        )}
      >
        <span
          aria-hidden="true"
          data-light={lightOfIcon(mark)}
          className="flex size-[18px] flex-none items-center kind-ink justify-center text-ink-3"
        >
          <Icon name={mark} solid />
        </span>
        <span className="min-w-0 flex-1 truncate">{starter.title}</span>
        {needs ? (
          <span title={needs} data-start-app="" className="flex flex-none">
            {app ? <AppMark c={app} /> : <Icon name="plug" size="s" className="text-ink-4" />}
          </span>
        ) : (
          <End />
        )}
      </button>
    </li>
  );
}

/** Over the row's end, so its words have the whole row until the tile opens. */
const End = () => (
  <span
    aria-hidden="true"
    className="work-tile-end absolute inset-y-0 right-2 flex items-center text-ink-3"
  >
    <Icon name="right" size="xs" />
  </span>
);
