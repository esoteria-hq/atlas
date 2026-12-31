// Home: the greeting, the day's line and the ask box, then what stops Atlas and Today's output.
import { useStore } from "@nanostores/react";
import { financialWords, moneyLine, realizedBasis, useFinancial } from "../../api/financial";
import { BookMark } from "../../components/book-mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { useRep } from "../../api/rep";
import { useTimeZone } from "../../api/settings";
import { isNews, needCounts, useNeeds } from "../../api/needs";
import { useModelOff } from "../../api/health";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { Icon, type IconName } from "../../components/icon";
import { ReadFailed, READ_COLUMN } from "../../components/page";
import { cn } from "../../lib/utils";
import { variant } from "../../lib/variant";
import { greetingDraw, rememberGreeted, useGreetedHere } from "../../store/home-greeted";
import { useNavigator } from "../../store/nav";
import { useOffline } from "../../store/reach";
import { useReadPageAhead } from "../page-reads";
import { needsSentence, waitingWords } from "../needs/NeedsLine";
import { TopBarEnd, useScreenMeta } from "../shell/screen-meta";
import { HomeAsk } from "./HomeAsk";
import { HomeToday, meetingLeaves, useToday } from "./HomeToday";
import { HomeModelNudge } from "./HomeModelNudge";
import { HomeModelStatus } from "./HomeModelStatus";
import { HomeLane } from "./home-row";
import { HomeNeeds } from "./HomeNeeds";
import { $homeOutput, HomeOutput } from "./HomeOutput";
import { homeGreeting, momentIn } from "./greeting";
import { useFirstDiscovery, discoveryWords } from "../../api/first-discovery";
import { useDocuments } from "../../api/documents";
import { useHandledToday } from "../../api/today-activity";
import { useMailAccount } from "../../api/mail";
import { useRoutines } from "../../api/routines";
import type { CalendarMeeting } from "../../api/meetings";
import { ConnectMail } from "./ConnectMail";
import { ThemeKey } from "./ThemeKey";
import { HomeClock } from "./HomeClock";
import { asksForMailOf, connectFirstRun } from "./first-run";
import { DiscoveryProgress } from "./DiscoveryProgress";
import { every } from "../../lib/timers";
import { SHORT_WINDOW } from "../../components/orb/sun-path";
import { useShorterThan } from "../../lib/use-window-height";
import { bookWord } from "../../lib/words";

export function HomeScreen() {
  useScreenMeta({ crumbs: [["Home"]] });
  const user = useRep();
  const discoveryQuery = useFirstDiscovery();
  const mail = useMailAccount();
  const asksForMail = asksForMailOf(discoveryQuery.data, mail);
  const discovery =
    discoveryQuery.data?.state === "waiting" && !asksForMail ? undefined : discoveryQuery.data;
  const discovering = discoveryWords(discovery);
  const discoveryOutOfDate = useOutOfDate([discoveryQuery]);
  const greeting = useGreeting(user.isPending, user.data?.name ?? null, useOffline());
  const {
    items,
    bothListsRead: needsRead,
    failed: needsFailed,
    retry: needsRetry,
    busy: needsBusy,
  } = useNeeds();
  const needs = needsSentence(items);
  const output = useStore($homeOutput);
  const today = useToday();
  // Under this the whole of it, down to the row, would not fit: the clock goes small.
  const tight = useShorterThan(SHORT_WINDOW);
  const next = today.next;
  const quiet = items.length === 0 && output !== "some";
  const firstRun = connectFirstRun(asksForMail, items.length, output)
    ? "connect"
    : quiet && discovery?.state === "investigating"
      ? "looking"
      : null;
  const pressing = needCounts(items).now > 0;
  const modelOff = useModelOff();
  const offline = useOffline();
  const [openFirst, setOpenFirst] = useState<(() => void) | null>(null);
  const onShut = (open: (() => void) | null) => setOpenFirst(() => open);
  const invitation: HomeInvitation = firstRun
    ? "none"
    : pressing
      ? openFirst
        ? "show-me"
        : "card"
      : modelOff
        ? "none"
        : "door";
  const counts = { ...needCounts(items), news: needCounts(items.filter(isNews)).all };

  return (
    <div
      data-home=""
      data-home-invitation={invitation}
      className="page-in relative flex min-h-full flex-col"
    >
      <TopBarEnd>
        <ThemeKey />
      </TopBarEnd>
      {/* The hour and the ask stand a little over the middle of the room the day's things leave. */}
      <span aria-hidden="true" className="flex-[2]" />
      <div
        className={cn(
          READ_COLUMN,
          "flex flex-none flex-col gap-7 pt-6 pb-7 max-[760px]:gap-5 max-[760px]:pt-4",
          tight && "gap-4 pt-1 pb-4 max-[760px]:pt-1",
        )}
      >
        <section
          data-first-run={firstRun ?? undefined}
          data-home-words=""
          className={cn("flex flex-col items-center gap-3 text-center", tight && "gap-1.5")}
        >
          <div className="flex w-full flex-col gap-1.5">
            <div data-home-head="" className="flex items-center justify-center gap-0.5">
              <h1
                className="m-0 min-h-[33px] min-w-0 font-display"
                aria-label={greeting ?? undefined}
                tabIndex={-1}
              >
                <Greeting words={greeting} small={tight || !!firstRun} meetings={today.left} />
              </h1>
            </div>
            {needsFailed && !firstRun ? (
              <div className="flex justify-center">
                <ReadFailed what="what needs you" onRetry={needsRetry} busy={needsBusy} />
              </div>
            ) : (
              <p className="m-0 min-h-[22px] text-row leading-[1.55] text-ink-3">
                {firstRun === "connect" ? (
                  "Connect your email and Atlas starts looking."
                ) : needs ? (
                  // The same two numbers as Needs you, and a way there.
                  <Waiting {...counts} />
                ) : (
                  (discovering ??
                  (!greeting || discoveryQuery.isPending
                    ? ""
                    : !needsRead
                      ? ""
                      : // With nothing today either, Home's empty state is this one line.
                        output === "empty"
                        ? "Atlas hasn't found anything yet today."
                        : "Nothing needs you right now."))
                )}
              </p>
            )}
            {!needs && asksForMail && (
              <div className="mt-3 w-full empty:hidden">
                <ConnectMail main={firstRun === "connect"} />
              </div>
            )}
            {discoveryOutOfDate &&
              !needs &&
              discovering &&
              firstRun !== "connect" &&
              !(needsFailed && !firstRun) && <OutOfDateNote />}
            {!firstRun && <FinancialLines />}
            <HomeModelStatus />
          </div>
        </section>
        <HomeAsk
          nextMeeting={next?.title ?? null}
          starts={!firstRun && !modelOff}
          phrase={invitation === "door"}
          offline={offline}
        />
        {!firstRun && !modelOff && items.length === 0 && !asksForMail && <HomeModelNudge />}
        <DiscoveryProgress state={discovery} />
      </div>
      <span aria-hidden="true" className="flex-[3]" />
      {/* One screen of it: the hour and the ask, and the day's things under them. */}
      <HomeLane hidden={!!firstRun}>
        <HomeNeeds onShut={onShut} showMe={invitation === "show-me" ? openFirst : null} />
        <HomeToday today={today} />
        <HomeOutput told={meetingLeaves(today).map((m) => m.id)} />
        <HomeRest />
      </HomeLane>
    </div>
  );
}

/** What waits on the user, as Needs you counts it: what stops Atlas, then what is ready for a
 * yes. */
function Waiting(counts: { stops: number; all: number; news: number }) {
  const navigator = useNavigator();
  return (
    <button
      type="button"
      data-raw="word"
      onClick={() => navigator.go("approvals")}
      className="rounded-[6px] font-medium text-ink underline-offset-4 hover:underline"
    >
      {waitingWords(counts)}
    </button>
  );
}

/** Where the rest of the day is kept: a key each, at the row's end. */
function HomeRest() {
  const navigator = useNavigator();
  const readAhead = useReadPageAhead();
  const hasDocuments = (useDocuments().data?.documents.length ?? 0) > 0;
  const routines = useRoutines().data?.routines ?? [];
  const activeRoutines = routines.filter((routine) => routine.on).length;
  const handledToday = useHandledToday();
  const rest: readonly { icon: IconName; words: string; go: () => void; ahead?: () => void }[] = [
    ...(handledToday > 0
      ? [
          {
            icon: "yes" as const,
            words: `${handledToday} handled today`,
            go: () => navigator.go("approvals", { tab: "done" }),
          },
        ]
      : []),
    { icon: "clock", words: "Activity", go: () => navigator.go("trail") },
    {
      icon: "repeat",
      words:
        activeRoutines > 0
          ? `${activeRoutines} ${activeRoutines === 1 ? "routine" : "routines"} on`
          : "Routines",
      go: () => navigator.go("routines"),
      ahead: () => readAhead("routines"),
    },
    ...(hasDocuments
      ? [{ icon: "doc" as const, words: "Documents", go: () => navigator.go("documents") }]
      : []),
  ];
  return (
    <div role="group" aria-label="More" className="home-rest">
      {rest.map(({ icon, words, go, ahead }) => (
        <button
          key={icon}
          type="button"
          data-raw="chip"
          aria-label={words}
          title={words}
          onPointerEnter={ahead}
          onFocus={ahead}
          onClick={go}
          className="leaf group flex items-center gap-2 rounded-[10px] px-3 text-meta whitespace-nowrap text-ink-2 hover:text-ink"
        >
          <Icon name={icon} size="s" />
          <span>{words}</span>
        </button>
      ))}
    </div>
  );
}

/** The greeting, its clock the one big figure on the page: "Friday 6:01 am · Ready, Dana" said as
 * one line, drawn as three. A greeting with no time in it is a plain title. */
function Greeting({
  words,
  small,
  meetings,
}: {
  words: string | null;
  small: boolean;
  meetings: readonly CalendarMeeting[];
}) {
  const said = words ? /^(\S+) (\S+)( [ap]m)? · (.+)$/.exec(words) : null;
  if (!said) return <span className="text-page">{words}</span>;
  const [, day = "", clock = "", half = "", rest = ""] = said;
  return <HomeClock words={{ day, clock, half, rest }} small={small} meetings={meetings} />;
}

export type HomeInvitation = "card" | "show-me" | "door" | "none";

function FinancialLines() {
  const summary = useFinancial();
  const navigator = useNavigator();
  const basis = summary ? realizedBasis(summary) : null;
  const books = basis
    ? (["grow", "save"] as const).filter((book) =>
        basis.figures.some((f) => f.book === book && f.amount_cents !== 0),
      )
    : [];
  if (!basis || !summary || books.length === 0) return null;
  return (
    <p
      role="group"
      aria-label={moneyLine(summary) ?? undefined}
      className="m-0 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-meta font-medium text-ink"
    >
      {books.map((book) => (
        <button
          key={book}
          type="button"
          onClick={() => navigator.go("trail", { tab: book })}
          className="inline-flex items-center gap-1.5 rounded-[6px] px-1 transition-colors hover:text-ink"
        >
          <BookMark book={book} />{" "}
          <b className="font-bold text-ink">{financialWords(basis.figures, book)}</b>{" "}
          {bookWord(book, true)}
        </button>
      ))}
      <span aria-hidden="true" className="-ml-4">
        this month
      </span>
    </p>
  );
}

const momentOf = (at: Date, zone: string | undefined) => {
  const { weekday, clock } = momentIn(at, zone);
  return `${weekday} ${clock}`;
};

const CLOCK_MS = 60_000;

/** `offline`: what is asked won't come, so the clock goes by this computer's own. */
function useGreeting(pending: boolean, name: string | null, offline: boolean): string | null {
  const fixed = variant("greeting") === "b";
  const firstVisit = useFirstVisit();
  const timeZone = useTimeZone();
  const zone = timeZone.data?.name;
  const [now, setNow] = useState(() => new Date());
  useEffect(
    () =>
      every(CLOCK_MS, () => {
        const at = new Date();
        setNow((was) => (momentOf(was, zone) === momentOf(at, zone) ? was : at));
      }),
    [zone],
  );
  const draw = fixed ? 0 : greetingDraw(momentOf(now, zone));
  if (!offline && (pending || timeZone.isPending || firstVisit === null)) return null;
  return homeGreeting(now, name, draw, firstVisit ?? false, zone);
}

function useFirstVisit(): boolean | null {
  const greeted = useGreetedHere();
  const used = useHasHistory(!greeted);
  const [first, setFirst] = useState<boolean | null>(greeted ? false : null);
  if (first === null && used !== undefined) setFirst(!used);
  useEffect(() => {
    if (first !== null) rememberGreeted();
  }, [first, used]);
  return first;
}

const HISTORY_KEY = ["home", "has-history"];

function useHasHistory(asking: boolean): boolean | undefined {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.onState((state) => {
        if (state === "open") void queries.invalidateQueries({ queryKey: HISTORY_KEY });
      }),
    [engine, queries],
  );
  return useQuery({
    queryKey: HISTORY_KEY,
    queryFn: () => engine.request("session.list", { limit: 1 }),
    select: (listed) => listed.sessions.length > 0,
    enabled: asking,
  }).data;
}
