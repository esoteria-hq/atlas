// The Rolodex: the pages Atlas keeps, one per person and company, as rows under their tabs.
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
import { after } from "../../lib/timers";
import { useNow } from "../../lib/use-now";

const FIND_SETTLES_MS = 250;

function usePlace() {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const { chat } = useChatStores();
  const background = useBackground();
  const named = nav.view?.tab ?? nav.tab;
  const [browse, setBrowse] = useState({
    tab: isRolodexTab(named) ? named : OPENING_TAB,
    explicit: false,
  });
  const [find, setFind] = useState(nav.view?.find ?? "");
  const [adding, setAdding] = useState(false);
  const pick = (next: typeof browse, words: string) => {
    setBrowse(next);
    setFind(words);
    navigator.remember({ tab: next.tab, find: words });
  };
  return {
    ...browse,
    find,
    adding,
    openAdd: () => setAdding(true),
    closeAdd: () => setAdding(false),
    pick: (key: RolodexTab) => pick({ tab: key, explicit: true }, find),
    showEveryone: () => pick({ tab: OPENING_TAB, explicit: false }, ""),
    typed: (words: string) => {
      setFind(words);
      navigator.remember({ tab: browse.tab, find: words });
    },
    ask: (text: string) => startSession(chat, navigator, text),
    background: (text: string, said: string) => askInBackground(background, text, said),
    reconnect: (connection: string) => navigator.go("connectors", { id: connection }),
    open: useOpenPage(),
  };
}

type Place = ReturnType<typeof usePlace>;

export function RolodexPage() {
  useScreenMeta({ crumbs: [["Rolodex"]] });
  const place = usePlace();
  const list = useRolodexList(LIST_OF[place.tab]);
  const now = useNow(60_000);
  const first = list.data?.pages[0];
  const zone = useRepZone();
  const filling = firstFillLine(first?.first_fill ?? NOT_BEGUN, now, zone);
  const stopped = first?.first_fill.stopped_by ?? null;

  return (
    <Page title="Rolodex" measure="wide">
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
      {place.adding && (
        <AddPageSheet
          initialKind={place.tab === "companies" ? "company" : "person"}
          onCreated={(path) => {
            place.closeAdd();
            place.open(path);
          }}
          onAskAtlas={() => {
            place.closeAdd();
            place.ask("Add someone to my Rolodex");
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

function Everyone({ list, place }: { list: ListRead; place: Place }) {
  const {
    ref: rowsRef,
    onKeyDown: onRowKey,
    onFocus: onRowFocus,
    focusFirst,
  } = useRovingList<HTMLDivElement>({ typeSelect: true, fromRest: true });
  const { find, tab, explicit } = place;
  const words = find.trim();
  const far = useFarFind(words);
  const read = list.data?.pages ?? [];
  const rows = read.flatMap((screen) => screen.pages);
  const lit = far && !explicit ? tabForFind({ found: far, browse: tab, words }) : tab;
  const tabName = TABS.find((each) => each.key === lit)?.label ?? lit;
  const shown = !words
    ? rows
    : far
      ? far.pages.filter((entry) => inTab(entry, lit))
      : rows.filter((entry) => inTab(entry, lit) && findHit(entry, find));
  const counts = far?.counts ?? read[0]?.counts ?? [];
  const noMatch = far?.pages.length === 0 && far.find_complete === true;
  const emptyInTab = `No matches in ${tabName}.`;

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    if (!words) return;
    const [only, ...more] = shown;
    if (!only) {
      if (noMatch) place.ask(`Who is ${words}?`);
    } else if (more.length === 0) place.open(only.path);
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
      <WhoToShow counts={counts} lit={lit} onPick={place.pick} />
      <div
        ref={rowsRef}
        onKeyDown={onRowKey}
        onFocus={onRowFocus}
        role="tabpanel"
        aria-label={tabName}
        className="flex flex-col"
      >
        {shown.length > 0 ? (
          shown.map((entry) => (
            <PageRow key={entry.path} entry={entry} onOpen={() => place.open(entry.path)} />
          ))
        ) : (
          <NoRow words={words} place={place} emptyFind={far ? { noMatch, emptyInTab } : null} />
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
            : noMatch
              ? `No one called ${words}`
              : far
                ? emptyInTab
                : ""
          : ""}
      </output>
    </>
  );
}

const DAILY: readonly RolodexTab[] = ["all", "clients", "prospects"];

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

function NoRow({
  words,
  place,
  emptyFind,
}: {
  words: string;
  place: Place;
  emptyFind: { noMatch: boolean; emptyInTab: string } | null;
}) {
  if (words && !emptyFind) return null;
  return (
    <div className="col-span-full">
      {emptyFind?.noMatch ? (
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
      ) : emptyFind ? (
        <Empty title={emptyFind.emptyInTab} />
      ) : (
        <Empty title="No one here">
          <Button variant="ghost" onClick={place.showEveryone}>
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
