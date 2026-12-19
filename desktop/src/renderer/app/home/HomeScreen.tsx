// Home: the greeting, the day's line and the ask box, then what stops Atlas and Today's output.
import { useStore } from "@nanostores/react";
import { financialWords, moneyLine, realizedBasis, useFinancial } from "../../api/financial";
import { BOOK, BookMark } from "../../components/book-mark";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { useRep } from "../../api/rep";
import { useTimeZone } from "../../api/settings";
import { needCounts, useNeeds } from "../../api/needs";
import { useModelOff } from "../../api/health";
import { Orb } from "../../components/orb/Orb";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, READ_COLUMN } from "../../components/page";
import { cn } from "../../lib/utils";
import { variant } from "../../lib/variant";
import { greetingDraw, rememberGreeted, useGreetedHere } from "../../store/home-greeted";
import { useNavigator } from "../../store/nav";
import { useReadPageAhead } from "../page-reads";
import { needsSentence } from "../needs/NeedsLine";
import { useScreenMeta } from "../shell/screen-meta";
import { AskBox } from "./AskBox";
import { HomeToday, useToday } from "./HomeToday";
import { HomeModelNudge } from "./HomeModelNudge";
import { HomeModelStatus } from "./HomeModelStatus";
import { HomeNeeds } from "./HomeNeeds";
import { $homeOutput, HomeOutput } from "./HomeOutput";
import { homeGreeting, momentIn } from "./greeting";
import { useFirstDiscovery, discoveryWords } from "../../api/first-discovery";
import { useTodayRecords } from "../../api/home-results";
import { useMailAccount } from "../../api/mail";
import { useRoutines } from "../../api/routines";
import { ConnectMail } from "./ConnectMail";
import { asksForMailOf, connectFirstRun } from "./first-run";
import { DiscoveryProgress } from "./DiscoveryProgress";
import { SayHint } from "../../components/say";
import { startSession, useChatStores, useDayPhrase } from "../session";
import { every } from "../../lib/timers";
import { useRovingList } from "../../components/use-roving-list";
import { useShorterThan } from "../../lib/use-window-height";

export function HomeScreen() {
  useScreenMeta({ crumbs: [["Home"]] });
  const rep = useRep();
  const discoveryQuery = useFirstDiscovery();
  const mail = useMailAccount();
  const asksForMail = asksForMailOf(discoveryQuery.data, mail);
  const discovery =
    discoveryQuery.data?.state === "waiting" && !asksForMail ? undefined : discoveryQuery.data;
  const discovering = discoveryWords(discovery);
  const discoveryOutOfDate = useOutOfDate([discoveryQuery]);
  const greeting = useGreeting(rep.isPending, rep.data?.name ?? null);
  const {
    items,
    bothListsRead: needsRead,
    failed: needsFailed,
    retry: needsRetry,
    busy: needsBusy,
  } = useNeeds();
  const needs = needsSentence(items);
  const output = useStore($homeOutput);
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
  const today = useToday();
  const tight = useShorterThan(600);
  const next = today.next;
  const quiet = items.length === 0 && output !== "some";
  const firstRun = connectFirstRun(asksForMail, items.length, output)
    ? "connect"
    : quiet && discovery?.state === "investigating"
      ? "looking"
      : null;
  const stopped = needCounts(items).stops > 0;
  const orbState = items.length ? "alerting" : firstRun === "looking" ? "thinking" : "idle";
  const modelOff = useModelOff();
  const [openFirst, setOpenFirst] = useState<(() => void) | null>(null);
  const onShut = (open: (() => void) | null) => setOpenFirst(() => open);
  const invitation: HomeInvitation = firstRun
    ? "none"
    : stopped
      ? openFirst
        ? "show-me"
        : "card"
      : modelOff
        ? "none"
        : "door";
  const day = [
    // Needs you's head alone: what else waits, and the money in play, are Needs you's to say.
    needs?.head,
    next ? `${next.title || "A meeting"} at ${next.time}.` : null,
  ].filter(Boolean);

  return (
    <div
      data-home-invitation={invitation}
      className={cn(
        READ_COLUMN,
        "flex flex-col gap-8 pt-3 pb-24 max-[760px]:gap-6 max-[760px]:pt-4",
        tight && "gap-5 pt-1 max-[760px]:gap-5 max-[760px]:pt-1",
      )}
    >
      <section
        data-first-run={firstRun ?? undefined}
        className={cn(
          "flex flex-col items-center gap-3 text-center",
          tight && "gap-1.5",
          firstRun && "mt-[8vh]",
        )}
      >
        {firstRun && <Orb size={72} state={orbState} />}
        <div className="flex w-full flex-col gap-1.5">
          <div data-home-head="" className="flex items-center justify-center gap-0.5">
            {/* Full-level orb draws at 0.36 radius, leaving 14% transparent canvas margin around the sphere. */}
            {!firstRun && (
              <span className={cn("flex-none", tight ? "-my-1" : "-my-1.5 -mr-px")}>
                <Orb size={tight ? 36 : 48} state={orbState} level="full" />
              </span>
            )}
            <h1 className="m-0 min-h-[33px] min-w-0 font-display text-page" tabIndex={-1}>
              {greeting}
            </h1>
          </div>
          {needsFailed && !firstRun ? (
            <div className="flex justify-center">
              <ReadFailed what="what needs you" onRetry={needsRetry} busy={needsBusy} />
            </div>
          ) : (
            <p className="m-0 min-h-[22px] text-row leading-[1.55] text-ink-3">
              {firstRun === "connect"
                ? "Connect your email and Atlas starts looking."
                : day.length
                  ? // What stops Atlas is said in ink, as Needs you says it.
                    day.map((words, i) => (
                      <Fragment key={i}>
                        {i > 0 && " "}
                        {i === 0 && needs?.stopped ? (
                          <span className="font-medium text-ink">{words}</span>
                        ) : (
                          words
                        )}
                      </Fragment>
                    ))
                  : (discovering ??
                    (!greeting || discoveryQuery.isPending
                      ? ""
                      : !needsRead
                        ? ""
                        : // With nothing today either, Home's empty state is this one line.
                          output === "empty"
                          ? "Atlas hasn't found anything yet today."
                          : "Nothing needs you right now."))}
            </p>
          )}
          {!day.length && asksForMail && <ConnectMail main={firstRun === "connect"} />}
          {discoveryOutOfDate &&
            !day.length &&
            discovering &&
            firstRun !== "connect" &&
            !(needsFailed && !firstRun) && <OutOfDateNote />}
          {!firstRun && <FinancialLines />}
          <HomeModelStatus />
        </div>
      </section>
      <AskBox />
      {invitation === "door" && <HomeSay />}
      {!firstRun && !modelOff && <HomeStarters nextMeeting={next?.title ?? null} />}
      {!firstRun && !modelOff && items.length === 0 && !asksForMail && <HomeModelNudge />}
      <DiscoveryProgress state={discovery} />
      <div
        ref={walkRef}
        onKeyDown={walkKeys}
        onFocus={walkFocus}
        hidden={!!firstRun}
        className="flex flex-col gap-8"
      >
        <HomeNeeds onShut={onShut} showMe={invitation === "show-me" ? openFirst : null} />
        <HomeOutput />
        <HomeToday today={today} />
        <HomePulseFooter hasMeetings={today.left.length > 0} />
      </div>
    </div>
  );
}

function HomeStarters({ nextMeeting }: { nextMeeting: string | null }) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  const prompts = [
    nextMeeting ? `Prep for ${nextMeeting}` : "Brief me on today",
    "Check my unread emails",
    "Summarize my open work",
  ];
  return (
    <div
      aria-label="Quick prompts"
      className="-mt-4 flex flex-wrap items-center justify-center gap-1.5"
    >
      {prompts.map((prompt) => (
        <button
          key={prompt}
          type="button"
          data-raw="chip"
          onClick={() => startSession(chat, navigator, prompt)}
          className="rounded-full border border-hair bg-paper-2 px-3 py-1 text-faint font-medium text-ink-2 transition-colors hover:bg-paper hover:text-ink"
        >
          {prompt}
        </button>
      ))}
    </div>
  );
}

function HomePulseFooter({ hasMeetings }: { hasMeetings: boolean }) {
  const navigator = useNavigator();
  const readAhead = useReadPageAhead();
  const routines = useRoutines().data?.routines ?? [];
  const activeRoutines = routines.filter((routine) => routine.on).length;
  const handledToday = (useTodayRecords().data ?? []).filter(
    (record) => record.kind === "did",
  ).length;
  const routineLabel =
    activeRoutines > 0
      ? `${activeRoutines} ${activeRoutines === 1 ? "routine" : "routines"} watching`
      : "Routines";
  return (
    <footer
      data-home-pulse-footer=""
      className="flex flex-wrap items-center justify-between gap-2 border-t border-hair-2 pt-3 text-meta text-ink-3"
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 tabular-nums">
        <button
          type="button"
          onPointerEnter={() => readAhead("routines")}
          onFocus={() => readAhead("routines")}
          onClick={() => navigator.go("routines")}
          className="text-ink-2 underline decoration-hair-2 underline-offset-[3px] hover:text-ink"
        >
          {routineLabel}
        </button>
        {!hasMeetings && (
          <>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onPointerEnter={() => readAhead("calendar")}
              onFocus={() => readAhead("calendar")}
              onClick={() => navigator.go("calendar")}
              className="text-ink-2 underline decoration-hair-2 underline-offset-[3px] hover:text-ink"
            >
              Calendar
            </button>
          </>
        )}
        {handledToday > 0 && (
          <>
            <span aria-hidden="true">·</span>
            <span>{handledToday} handled today</span>
          </>
        )}
      </div>
      <button
        type="button"
        onClick={() => navigator.go("trail")}
        className="text-ink-2 underline decoration-hair-2 underline-offset-[3px] hover:text-ink"
      >
        What Atlas did →
      </button>
    </footer>
  );
}

export type HomeInvitation = "card" | "show-me" | "door" | "none";

function HomeSay() {
  const today = useDayPhrase();
  return <SayHint say={[today]} className="-mt-3.5 justify-center" />;
}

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
      className="m-0 flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-meta text-ink-3 tabular-nums"
    >
      {books.map((book) => (
        <button
          key={book}
          type="button"
          onClick={() => navigator.go("trail", { tab: book })}
          className="inline-flex items-center gap-1.5 rounded-[6px] px-1 transition-colors hover:text-ink"
        >
          <BookMark book={book} /> {BOOK[book].word}{" "}
          <b className="font-medium text-ink">{financialWords(basis.figures, book)}</b>
        </button>
      ))}
      <span aria-hidden="true">this month</span>
    </p>
  );
}

const momentOf = (at: Date, zone: string | undefined) => {
  const { weekday, clock } = momentIn(at, zone);
  return `${weekday} ${clock}`;
};

const CLOCK_MS = 60_000;

function useGreeting(pending: boolean, name: string | null): string | null {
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
  return pending || timeZone.isPending || firstVisit === null
    ? null
    : homeGreeting(now, name, draw, firstVisit, zone);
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
