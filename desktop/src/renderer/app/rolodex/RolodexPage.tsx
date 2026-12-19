// The Rolodex: the pages Atlas keeps, one per person and company, as rows under their tabs.
import { useStore } from "@nanostores/react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  type RolodexFillStopped,
  type RolodexPageEntry,
  type RolodexPagesResult,
  useRolodexFind,
  useRolodexList,
} from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { isLong, ListItem, LongList } from "../../components/long-list";
import { Empty, Page, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { useNavigator } from "../../store/nav";
import { askInBackground, startSession, useBackground, useChatStores } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { useOpenPage } from "./open-page";
import { AddPageSheet } from "./AddPageSheet";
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
import { dayStartIn } from "../../lib/time";
import { after } from "../../lib/timers";
import { useNow } from "../../lib/use-now";

const FIND_SETTLES_MS = 250;
const WITHIN_REACH_JUMP_MIN_ROWS = 6;

function usePlace() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const { chat } = useChatStores();
  const background = useBackground();
  const named = nav.view?.tab ?? nav.tab;
  const [picked, setPicked] = useState<RolodexTab | null>(isRolodexTab(named) ? named : null);
  const tab = picked ?? OPENING_TAB;
  const [find, setFind] = useState(nav.view?.find ?? "");
  const [adding, setAdding] = useState(false);
  return {
    tab,
    find,
    adding,
    openAdd: () => setAdding(true),
    closeAdd: () => setAdding(false),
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
    background: (text: string, said: string) => askInBackground(background, text, said),
    reconnect: (connection: string) => navigator.go("connectors", { id: connection }),
    open: useOpenPage(),
  };
}

type Place = ReturnType<typeof usePlace>;

export function RolodexPage() {
  useScreenMeta({ crumbs: [["People"]] });
  const place = usePlace();
  const list = useRolodexList(LIST_OF[place.tab]);
  const now = useNow(60_000);
  const first = list.data?.pages[0];
  const zone = useRepZone();
  const dayStart = dayStartIn(now, zone);
  const reachRef = useRef<HTMLDivElement>(null);
  const filling = firstFillLine(first?.first_fill ?? NOT_BEGUN, now, zone);
  const stopped = first?.first_fill.stopped_by ?? null;
  const withinReachCount = first && first.within_reach.length > 0 ? first.within_reach_count : 0;

  const jumpToWithinReach = () => {
    const target = reachRef.current;
    if (!target) return;
    target.scrollIntoView?.({ behavior: "smooth", block: "start" });
    target.focus({ preventScroll: true });
  };

  return (
    <Page title="People" measure="wide">
      {first?.counts.some((tab) => tab.count > 0) ? (
        <>
          <Everyone
            list={list}
            place={place}
            dayStart={dayStart}
            zone={zone}
            withinReachCount={withinReachCount}
            onJumpWithinReach={jumpToWithinReach}
          />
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
            sectionRef={reachRef}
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
      {place.adding && (
        <AddPageSheet
          initialKind={place.tab === "companies" ? "company" : "person"}
          onCreated={(path) => {
            place.closeAdd();
            place.open(path);
          }}
          onAskAtlas={() => {
            place.closeAdd();
            place.ask("Add someone to People");
          }}
          onClose={place.closeAdd}
        />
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

function Reconnect({ stop, place }: { stop: RolodexFillStopped; place: Place }) {
  return (
    <Button variant="ghost" onClick={() => place.reconnect(stop.connection_id)}>
      Reconnect {stop.app}
    </Button>
  );
}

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
  if (stopped)
    return (
      <Empty title={stoppedLine(stopped)}>
        <Reconnect stop={stopped} place={place} />
        {filling && <p className="m-0 text-meta text-ink-3">{filling}</p>}
      </Empty>
    );
  if (filling) return <Empty title={filling} />;
  return (
    <Empty title="Atlas adds people as you work with them.">
      <Button variant="ghost" onClick={place.openAdd}>
        Add someone
      </Button>
    </Empty>
  );
}

function Everyone({
  list,
  place,
  dayStart,
  zone,
  withinReachCount,
  onJumpWithinReach,
}: {
  list: ListRead;
  place: Place;
  dayStart: number;
  zone: string | undefined;
  withinReachCount: number;
  onJumpWithinReach: () => void;
}) {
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
  const lit = far ? tabForFind(far.counts, tab) : tab;
  const shown = !words
    ? rows
    : far
      ? far.pages.filter((entry) => inTab(entry, lit))
      : rows.filter((entry) => findHit(entry, find));
  const counts = far?.counts ?? read[0]?.counts ?? [];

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
        <Button variant="ghost" onClick={place.openAdd}>
          <Icon name="plus" size="xs" />
          Add someone
        </Button>
      </div>
      <WhoToShow
        counts={counts}
        lit={lit}
        onPick={(key) => place.pick(key, find)}
        withinReach={
          !words && withinReachCount > 0 && shown.length > WITHIN_REACH_JUMP_MIN_ROWS
            ? { count: withinReachCount, onJump: onJumpWithinReach }
            : null
        }
      />
      <div
        ref={rowsRef}
        onKeyDown={onRowKey}
        onFocus={onRowFocus}
        role="tabpanel"
        aria-label={TABS.find((t) => t.key === lit)?.label}
        className="flex flex-col"
      >
        {shown.length > 0 ? (
          isLong(shown.length) ? (
            <RolodexLong entries={shown} now={dayStart} zone={zone} onOpen={place.open} />
          ) : (
            shown.map((entry) => (
              <PageRow
                key={entry.path}
                entry={entry}
                now={dayStart}
                zone={zone}
                onOpen={() => place.open(entry.path)}
              />
            ))
          )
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

function RolodexLong({
  entries,
  now,
  zone,
  onOpen,
}: {
  entries: readonly RolodexPageEntry[];
  now: number;
  zone: string | undefined;
  onOpen: (path: string) => void;
}) {
  const firstPath = entries[0]?.path;
  const draw = (entry: RolodexPageEntry) => (
    <ul role="presentation" className="m-0 list-none p-0">
      <ListItem className="list-none">
        {entry.path !== firstPath && <span aria-hidden="true" className="hidden" />}
        <PageRow entry={entry} now={now} zone={zone} onOpen={() => onOpen(entry.path)} />
      </ListItem>
    </ul>
  );
  return (
    <LongList
      items={entries}
      keyOf={(entry) => entry.path}
      typeOf={() => "row"}
      isRow={() => true}
      estimate={56}
      draw={draw}
    />
  );
}

const DAILY: readonly RolodexTab[] = ["all", "owed", "cold", "clients", "prospects"];

function WhoToShow({
  counts,
  lit,
  onPick,
  withinReach,
}: {
  counts: RolodexPagesResult["counts"];
  lit: RolodexTab;
  onPick: (key: RolodexTab) => void;
  withinReach: { count: number; onJump: () => void } | null;
}) {
  const all = tabsFor(counts, lit);
  const daily = DAILY.flatMap((key) => all.filter((t) => t.key === key)).map((t) =>
    t.key === "owed" && t.count > 0 ? { ...t, flag: "needs your follow-up" } : t,
  );
  const more = all.filter((t) => !DAILY.includes(t.key) && !PAGE_TABS.includes(t.key));
  const pages = all.filter((t) => PAGE_TABS.includes(t.key));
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
      {withinReach && (
        <Button variant="quiet" size="sm" onClick={withinReach.onJump} className="ml-auto">
          <span aria-hidden="true" className="size-[7px] flex-none rounded-full bg-grow" />
          <span>
            Within reach <span className="text-ink-3">·</span>{" "}
            <span className="tabular-nums">{withinReach.count}</span>
          </span>
        </Button>
      )}
    </div>
  );
}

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

function useFarFind(words: string): RolodexPagesResult | null {
  const [settled, setSettled] = useState("");
  useEffect(() => after(FIND_SETTLES_MS, () => setSettled(words)), [words]);
  const far = useRolodexFind(settled);
  return settled && settled === words ? (far.data ?? null) : null;
}
