// The Rolodex: the pages Atlas keeps, one per person and company, as rows under their tabs.
import { useStore } from "@nanostores/react";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import {
  type RolodexFillStopped,
  type RolodexPageEntry,
  type RolodexPagesResult,
  useRolodexFind,
  useRolodexList,
} from "../../api/rolodex-pages";
import type { CalendarMeeting } from "../../api/meetings";
import { useNeeds } from "../../api/needs";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { AtlasOut, useUnanswered } from "../../components/atlas-out";
import { Empty, Page, ReadFailed, Skeleton, Tabs } from "../../components/page";
import { Button } from "../../components/ui/button";
import { SearchField } from "../../components/ui/search-field";
import { useRovingList } from "../../components/use-roving-list";
import { Walk, WalkGroup } from "../../components/walk";
import { useNavigator } from "../../store/nav";
import { askInBackground, startSession, useBackground, useChatStores } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { useOpenPage } from "./open-page";
import { AddPageSheet } from "./AddPageSheet";
import { type NextWith, PageCard, PageRow } from "./PageRow";
import {
  draftWords,
  entryThem,
  meetingsWith,
  needsAbout,
  nextOf,
  useMeetingsAround,
} from "../calendar";
import {
  countOf,
  findHit,
  inTab,
  isRolodexTab,
  LIST_OF,
  OPENING_TAB,
  PAGE_TABS,
  type RolodexTab,
  STRETCHES,
  stretchOf,
  TABS,
  tabForFind,
  tabsFor,
} from "./rolodex-tabs";
import { firstFillLine, introAsk, stoppedLine } from "./rolodex-words";
import { markAsked } from "../../store/asked";
import { WithinReach } from "./WithinReach";
import { dayStartIn } from "../../lib/time";
import { after } from "../../lib/timers";
import { useNow } from "../../lib/use-now";
import { useNarrowerThan } from "../../lib/use-window-width";

const FIND_SETTLES_MS = 250;
/** Up to this many in a tab stand as cards, faces large; more are rows in columns, so a name is
 * found. */
const CARDS_MOST = 60;
/** The tabs that mix everyone together, so each page says what they are to the user. */
const MIXED: readonly RolodexTab[] = ["all", "owed", "cold"];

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
  const open = useOpenPage();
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
    moves: {
      review: (card: string) => navigator.go("approvals", { tab: card }),
      openMeeting: (m: CalendarMeeting) => navigator.go("meeting", { id: m.id }),
      open: (entry: RolodexPageEntry) => open(entry.path),
      ask: (entry: RolodexPageEntry, what: string) => {
        const went = askInBackground(
          background,
          `${what} (${entry.name}, People page ${entry.path})`,
          "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
        );
        if (went) markAsked(entry.path, what);
      },
    },
    reconnect: (connection: string) => navigator.go("connectors", { id: connection }),
    open,
  };
}

type Place = ReturnType<typeof usePlace>;

export function RolodexPage() {
  useScreenMeta({ crumbs: [["People"]] });
  const place = usePlace();
  const list = useRolodexList(LIST_OF[place.tab]);
  const now = useNow(60_000);
  const out = useUnanswered([list]);
  const first = list.data?.pages[0];
  const holds = first?.counts.some((tab) => tab.count > 0) ? first : null;
  const zone = useRepZone();
  const dayStart = dayStartIn(now, zone);
  const filling = firstFillLine(first?.first_fill ?? NOT_BEGUN, now, zone);
  const stopped = first?.first_fill.stopped_by ?? null;
  return (
    <Page
      title="People"
      measure="walk"
      className="people-page"
      right={
        holds && (
          <Button variant="quiet" size="sm" onClick={place.openAdd}>
            <Icon name="plus" size="xs" />
            Add someone
          </Button>
        )
      }
    >
      {out ? (
        <AtlasOut />
      ) : holds ? (
        <>
          <Everyone list={list} place={place} dayStart={dayStart} zone={zone}>
            <WithinReach
              first={holds.within_reach}
              count={holds.within_reach_count}
              onOpen={(link) => place.open(link.path)}
              onIntro={(reach) =>
                place.background(
                  introAsk(reach),
                  "Atlas is drafting the intro. It waits in Needs you unless one of your rules lets it go.",
                )
              }
            />
          </Everyone>
          {filling && <p className="m-0 text-meta text-ink-3">{filling}</p>}
          {stopped && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="m-0 text-meta text-ink-3">{stoppedLine(stopped)}</p>
              <Reconnect stop={stopped} place={place} />
            </div>
          )}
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
      <Empty icon="people" title={stoppedLine(stopped)}>
        <Reconnect stop={stopped} place={place} />
        {filling && <p className="m-0 text-meta text-ink-3">{filling}</p>}
      </Empty>
    );
  if (filling) return <Empty icon="people" title={filling} />;
  return (
    <Empty icon="people" title="Atlas adds people as you work with them.">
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
  children,
}: {
  list: ListRead;
  place: Place;
  dayStart: number;
  zone: string | undefined;
  /** What stands past the last of them. */
  children: ReactNode;
}) {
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
  // By what the tab holds, never by what is typed, so finding someone never changes the look.
  const held = countOf(read[0]?.counts ?? [], tab);
  const cards = held <= CARDS_MOST;
  const now = useNow(60_000);
  const meetings = useMeetingsAround(now, cards);
  const needs = useNeeds().items;
  const nextWith = (entry: RolodexPageEntry): NextWith => {
    if (entry.kind !== "person") return { draft: null, meeting: null };
    const them = entryThem(entry);
    const [draft] = needsAbout(needs, them);
    return {
      draft: draft ? { ...draftWords(draft), card: draft.part.card.id } : null,
      meeting: nextOf(meetingsWith(meetings, them), now, zone),
    };
  };
  const reached = new Set(read[0]?.within_reach.map((reach) => reach.page.path));
  const saysKind = MIXED.includes(lit);
  // Companies, deals and topics have no last word between them and the user: one stretch.
  const people = shown.some((entry) => entry.kind === "person");
  const stretches = people
    ? STRETCHES.map((one) => ({
        ...one,
        // Whoever stands Within reach is there with the way to them, and only there.
        entries: shown.filter(
          (entry) =>
            stretchOf(entry, dayStart, zone) === one.key &&
            !(one.key === "never" && lit === "all" && !words && reached.has(entry.path)),
        ),
      })).filter((one) => one.entries.length > 0)
    : [
        {
          key: lit,
          name: TABS.find((t) => t.key === lit)?.label ?? "Everyone",
          entries: shown,
        },
      ];
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
    focusFirst,
  } = useRovingList<HTMLDivElement>({ typeSelect: true, fromRest: true, columns: cards });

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
      <div className="flex items-center justify-between gap-3">
        <WhoToShow counts={counts} lit={lit} onPick={(key) => place.pick(key, find)} />
        <SearchField
          value={find}
          onValue={place.typed}
          onSubmit={onSubmit}
          placeholder="Find"
          label="Find someone"
          anchor="find"
          className="w-[200px] flex-none"
        />
      </div>
      {shown.length > 0 ? (
        <Walk label={TABS.find((t) => t.key === lit)?.label ?? "People"} className="people">
          <div
            ref={rowsRef}
            onKeyDown={onRowKey}
            onFocus={onRowFocus}
            role="tabpanel"
            aria-label={TABS.find((t) => t.key === lit)?.label}
            className="contents"
          >
            {stretches.map((stretch) => (
              <WalkGroup
                key={stretch.key}
                name={stretch.name}
                count={stretch.entries.length}
                className={cards ? "walk-rows" : "walk-rows people-rows"}
              >
                {stretch.entries.map((entry) => {
                  const drawn = {
                    entry,
                    now: dayStart,
                    zone,
                    saysKind,
                    onOpen: () => place.open(entry.path),
                  };
                  return cards ? (
                    <PageCard
                      key={entry.path}
                      {...drawn}
                      next={nextWith(entry)}
                      clock={now}
                      moves={place.moves}
                    />
                  ) : (
                    <PageRow key={entry.path} {...drawn} moves={place.moves} />
                  );
                })}
              </WalkGroup>
            ))}
          </div>
          {!words && list.hasNextPage && (
            <div className="flex flex-none items-center">
              <Button
                variant="quiet"
                disabled={list.isFetchingNextPage}
                onClick={() => void list.fetchNextPage()}
              >
                Show more
              </Button>
            </div>
          )}
          {!words && lit === "all" && children}
        </Walk>
      ) : (
        <NoRow words={words} place={place} />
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

const DAILY: readonly RolodexTab[] = ["all", "owed", "cold", "clients", "prospects"];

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
  const daily = DAILY.flatMap((key) => all.filter((t) => t.key === key)).map((t) =>
    t.key === "owed" && t.count > 0 ? { ...t, flag: "needs your follow-up" } : t,
  );
  const more = all.filter((t) => !DAILY.includes(t.key) && !PAGE_TABS.includes(t.key));
  const pages = all.filter((t) => PAGE_TABS.includes(t.key));
  // One row whatever the width: a narrow one folds the pages that aren't people in with the rest.
  const narrow = useNarrowerThan(1_180);
  if (narrow)
    return (
      <Tabs
        tabs={[...daily, ...more, ...pages]}
        current={lit}
        onPick={onPick}
        label="Who to show"
        moreLabel="More"
      />
    );
  return (
    <div className="flex min-w-0 items-center gap-2">
      <Tabs
        tabs={[...daily, ...more]}
        current={lit}
        onPick={onPick}
        label="Who to show"
        row="people"
        moreLabel="More relationships"
      />
      {pages.length > 0 && (
        <Tabs
          tabs={pages}
          current={lit}
          onPick={onPick}
          label="Companies, deals and topics"
          row="people"
        />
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
