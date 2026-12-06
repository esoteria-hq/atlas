// The Rolodex (old Atlas apps/desktop/src/renderer/views/atlas/RolodexScreen.tsx;
// .scratch/rolodex-wiki/spec.md, The app): the pages Atlas keeps, one per person and company, as
// rows under their tabs from each page's top block (rolodex.pages), read a screen at a time: the
// lit tab's first rows with every tab's count, then Show more for the next. A row is a name and a
// company and nothing else: what the user owes, when they last spoke and what they are to the user
// are on the page it opens. Find looks at every page, whatever tab is lit, narrowing the rows on
// screen at once and then by the engine's answer, and the tabs then count what it found. Within
// reach is who is one introduction away; while the first fill goes on, a line says how far back
// it has read. Coming in from elsewhere starts clean; Back returns to the tab and find the user
// left.
import { useStore } from "@nanostores/react";
import { type FormEvent, useEffect, useState } from "react";
import {
  type RolodexFillStopped,
  type RolodexPagesResult,
  useRolodexFind,
  useRolodexList,
} from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { Empty, Page, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { useNavigator } from "../../store/nav";
import { askInBackground, startSession, useBackground, useChatStores } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { useOpenPage } from "./open-page";
import { PageRow } from "./PageRow";
import {
  findHit,
  inTab,
  isRolodexTab,
  LIST_OF,
  OPENING_TAB,
  PAGE_TABS,
  type RolodexTab,
  TABS,
  tabForFind,
  tabsFor,
} from "./rolodex-tabs";
import { firstFillLine, introAsk, stoppedLine } from "./rolodex-words";
import { WithinReach } from "./WithinReach";
import { after } from "../../lib/timers";

/** How long Find waits after typing before it asks the engine. */
const FIND_SETTLES_MS = 250;

/** Where the user is on the Rolodex: the tab picked and what Find holds, both remembered for
 * Back; and asking Atlas, and opening a page. */
function usePlace() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const { chat } = useChatStores();
  const background = useBackground();
  const named = nav.view?.tab ?? nav.tab;
  const [picked, setPicked] = useState<RolodexTab | null>(isRolodexTab(named) ? named : null);
  const tab = picked ?? OPENING_TAB;
  const [find, setFind] = useState(nav.view?.find ?? "");
  return {
    tab,
    find,
    pick: (key: RolodexTab, words = "") => {
      setPicked(key);
      setFind(words);
      navigator.remember({ tab: key, find: words });
    },
    typed: (words: string) => {
      setFind(words);
      navigator.remember({ tab, find: words });
    },
    ask: (text: string) => startSession(chat, navigator, text),
    /** Drafted in a chat of its own; the user stays on the Rolodex. */
    background: (text: string, said: string) => askInBackground(background, text, said),
    /** The lost connection's own drawer on Connectors, which signs in again. */
    reconnect: (connection: string) => navigator.go("connectors", { id: connection }),
    open: useOpenPage(),
  };
}

type Place = ReturnType<typeof usePlace>;

export function RolodexPage() {
  useScreenMeta({ crumbs: [["Rolodex"]] });
  const place = usePlace();
  const list = useRolodexList(LIST_OF[place.tab]);
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date().getTime();
  const first = list.data?.pages[0];
  const zone = useRepZone();
  const filling = firstFillLine(first?.first_fill ?? NOT_BEGUN, now, zone);
  const stopped = first?.first_fill.stopped_by ?? null;

  return (
    // R53: no head count; the Everyone tab carries it.
    <Page title="Rolodex" icon="people" measure="read">
      {first?.counts.some((tab) => tab.count > 0) ? (
        <>
          <Everyone list={list} place={place} />
          {filling && <p className="m-0 text-meta text-ink-3">{filling}</p>}
          {stopped && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="m-0 text-meta text-ink-3">{stoppedLine(stopped)}</p>
              <Reconnect stop={stopped} place={place} />
            </div>
          )}
          <WithinReach
            first={first.within_reach}
            count={first.within_reach_count}
            onOpen={(link) => place.open(link.path)}
            onIntro={(reach) =>
              place.background(
                introAsk(reach),
                "Atlas is drafting the intro. It waits in Needs you unless one of your rules lets it go.",
              )
            }
          />
        </>
      ) : (
        <NoOne read={list} filling={filling} stopped={stopped} place={place} />
      )}
    </Page>
  );
}

type ListRead = ReturnType<typeof useRolodexList>;

const NOT_BEGUN = {
  begun: false,
  done: false,
  going_on: false,
  reached_back_to: null,
  people_left: null,
  stopped_by: null,
};

/** Reconnect, by the app's name, for the first fill a lost sign-in stopped. */
function Reconnect({ stop, place }: { stop: RolodexFillStopped; place: Place }) {
  return (
    <Button variant="ghost" onClick={() => place.reconnect(stop.connection_id)}>
      Reconnect {stop.app}
    </Button>
  );
}

/** A Rolodex with no page to show: opening, unread, stopped partway, still filling, or empty. */
function NoOne({
  read,
  filling,
  stopped,
  place,
}: {
  read: ListRead;
  filling: string | null;
  stopped: RolodexFillStopped | null;
  place: Place;
}) {
  if (read.isPending) return <Skeleton rows={5} height={56} lines={1} />;
  if (read.isError)
    return (
      <ReadFailed what="your people" busy={read.isFetching} onRetry={() => void read.refetch()} />
    );
  // Stopped partway by a lost sign-in: why, and Reconnect, never the welcome of a Rolodex done;
  // under them how far the rest has got, while another source goes on.
  if (stopped)
    return (
      <Empty title={stoppedLine(stopped)}>
        <Reconnect stop={stopped} place={place} />
        {filling && <p className="m-0 text-meta text-ink-3">{filling}</p>}
      </Empty>
    );
  // Still filling: the engine's own line of how far it is, one line (R29).
  if (filling) return <Empty title={filling} />;
  return (
    <Empty title="Atlas adds people as you work with them.">
      <Button variant="ghost" onClick={() => place.ask("Add someone to my Rolodex")}>
        Add someone
      </Button>
    </Empty>
  );
}

/** Find with Add someone beside it, the tabs, the rows and Show more. */
function Everyone({ list, place }: { list: ListRead; place: Place }) {
  // The rows walk by arrow, and a name's first letters go to it.
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
    focusFirst,
  } = useRovingList<HTMLDivElement>({ typeSelect: true, fromRest: true });
  const { find, tab } = place;
  const words = find.trim();
  const far = useFarFind(words);
  const read = list.data?.pages ?? [];
  const rows = read.flatMap((screen) => screen.pages);
  // Until Atlas answers, Find narrows the rows on screen; then Atlas's answer is what fits, and
  // the tabs count it.
  const lit = far ? tabForFind(far.counts, tab) : tab;
  const shown = !words
    ? rows
    : far
      ? far.pages.filter((entry) => inTab(entry, lit))
      : rows.filter((entry) => findHit(entry, find));
  const counts = far?.counts ?? read[0]?.counts ?? [];

  // Enter opens the one match, asks Atlas when there is none, else steps into the rows.
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!words) return;
    const [only, ...more] = shown;
    if (!only) place.ask(`Who is ${words}?`);
    else if (more.length === 0) place.open(only.path);
    else focusFirst();
  };

  return (
    <>
      <div className="flex min-w-0 items-center gap-3">
        <SearchField
          value={find}
          onValue={place.typed}
          onSubmit={onSubmit}
          placeholder="Find someone"
          label="Find someone"
          anchor="find"
          className="flex-1"
        />
        <Button variant="ghost" onClick={() => place.ask("Add someone to my Rolodex")}>
          <Icon name="plus" size="xs" />
          Add someone
        </Button>
      </div>
      <WhoToShow counts={counts} lit={lit} onPick={(key) => place.pick(key, find)} />
      <div
        ref={rowsRef}
        onKeyDown={onRowKey}
        onFocus={onRowFocus}
        role="tabpanel"
        aria-label={TABS.find((t) => t.key === lit)?.label}
        className="flex flex-col"
      >
        {shown.length > 0 ? (
          shown.map((entry) => (
            <PageRow key={entry.path} entry={entry} onOpen={() => place.open(entry.path)} />
          ))
        ) : (
          <NoRow words={words} place={place} />
        )}
      </div>
      {!words && list.hasNextPage && (
        <Button
          variant="ghost"
          disabled={list.isFetchingNextPage}
          onClick={() => void list.fetchNextPage()}
        >
          Show more
        </Button>
      )}
      <output className="sr-only">
        {words
          ? shown.length
            ? `${shown.length} ${shown.length === 1 ? "page" : "pages"}`
            : `No one called ${words}`
          : ""}
      </output>
    </>
  );
}

/** Who to show: Everyone, Clients and Prospects as tabs; every other relationship, who the user
 * owes and who is going cold one menu away. */
const DAILY: readonly RolodexTab[] = ["all", "clients", "prospects"];

/** The people's tabs, then beside them the pages that aren't anyone: Companies, Deals and Topics,
 * each a list of its own (the user, 2026-11-26), never in the people's menu of relationships. */
function WhoToShow({
  counts,
  lit,
  onPick,
}: {
  counts: RolodexPagesResult["counts"];
  lit: RolodexTab;
  onPick: (key: RolodexTab) => void;
}) {
  const all = tabsFor(counts, lit);
  const daily = DAILY.flatMap((key) => all.filter((t) => t.key === key));
  const more = all.filter((t) => !DAILY.includes(t.key) && !PAGE_TABS.includes(t.key));
  const pages = all.filter((t) => PAGE_TABS.includes(t.key));
  // Each control at most four segments (R24): the people's daily tabs, then one segment holding
  // the rest; the other pages' three always fit.
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Tabs
        tabs={[...daily, ...more]}
        current={lit}
        onPick={onPick}
        label="Who to show"
        moreLabel="More relationships"
      />
      {pages.length > 0 && (
        <Tabs tabs={pages} current={lit} onPick={onPick} label="Companies, deals and topics" />
      )}
    </div>
  );
}

/** Why a tab shows no one, and the way on: ask Atlas who that is, or show everyone. */
function NoRow({ words, place }: { words: string; place: Place }) {
  return (
    <div className="col-span-full">
      {words ? (
        <Empty
          title={
            <>
              No one called “<bdi>{words}</bdi>”.
            </>
          }
        >
          <Button variant="ghost" onClick={() => place.ask(`Who is ${words}?`)}>
            Ask Atlas who that is
          </Button>
        </Empty>
      ) : (
        <Empty title="No one here">
          <Button variant="ghost" onClick={() => place.pick("all")}>
            Show everyone
          </Button>
        </Empty>
      )}
    </div>
  );
}

/** The engine's answer to Find once typing settles: every page holding the words, best first,
 * each saying the tabs it shows on, with each tab's count of them; null until then. */
function useFarFind(words: string): RolodexPagesResult | null {
  const [settled, setSettled] = useState("");
  useEffect(() => after(FIND_SETTLES_MS, () => setSettled(words)), [words]);
  const far = useRolodexFind(settled);
  return settled && settled === words ? (far.data ?? null) : null;
}
