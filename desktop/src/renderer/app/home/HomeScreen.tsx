// Home (brand v5, from old Atlas apps/desktop/src/renderer/views/atlas/HomeScreen.tsx): Atlas's
// orb on the greeting's line, one line of what the day holds, the ask box, then Today's output
// (what Atlas wrote, found and did for the day, the morning brief open) and what
// stops Atlas (its questions and stuck cards, the first open and the rest a line each), what stops
// Atlas first whenever anything does (A-R18), then today's meetings. Nothing here is only a link to
// somewhere else: the work itself is on the first screen.
import { useStore } from "@nanostores/react";
import { financialWords, moneyBasis, moneyLine, useFinancial } from "../../api/financial";
import { BOOK, BookMark } from "../../components/book-mark";
import { useTally } from "../../api/worth";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useEffect, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { useRep } from "../../api/rep";
import { needCounts, useNeeds } from "../../api/needs";
import { useModelOff } from "../../api/health";
import { Orb } from "../../components/orb/Orb";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, READ_COLUMN } from "../../components/page";
import { cn } from "../../lib/utils";
import { variant } from "../../lib/variant";
import { greetingDraw, rememberGreeted, useGreetedHere } from "../../store/home-greeted";
import { useNavigator } from "../../store/nav";
import { needsSentence } from "../needs/NeedsLine";
import { useScreenMeta } from "../shell/screen-meta";
import { AskBox } from "./AskBox";
import { HomeToday, useToday } from "./HomeToday";
import { HomeNeeds } from "./HomeNeeds";
import { $homeOutput, HomeOutput } from "./HomeOutput";
import { dayPartAt, homeGreeting } from "./greeting";
import { useFirstDiscovery, discoveryWords } from "../../api/first-discovery";
import { useMailAccount } from "../../api/mail";
import { ConnectMail } from "./ConnectMail";
import { asksForMailOf, connectFirstRun } from "./first-run";
import { DiscoveryProgress } from "./DiscoveryProgress";
import { SayHint } from "../../components/say";
import { useDayPhrase } from "../session";
import { every } from "../../lib/timers";
import { useRovingList } from "../../components/use-roving-list";
import { useShorterThan } from "../../lib/use-window-height";

export function HomeScreen() {
  useScreenMeta({ crumbs: [["Home"]] });
  const rep = useRep();
  const discoveryQuery = useFirstDiscovery();
  // `waiting` is a check not started: it asks for email only while none is connected (live
  // 2026-11-03 it asked with Gmail connected).
  const mail = useMailAccount();
  const asksForMail = asksForMailOf(discoveryQuery.data, mail);
  const discovery =
    discoveryQuery.data?.state === "waiting" && !asksForMail ? undefined : discoveryQuery.data;
  const discovering = discoveryWords(discovery);
  const discoveryOutOfDate = useOutOfDate([discoveryQuery]);
  const greeting = useGreeting(rep.isPending, rep.data?.name ?? null);
  // Everything that needs the user, wherever it was asked, said in the words Needs you says it.
  const {
    items,
    loaded: needsRead,
    failed: needsFailed,
    retry: needsRetry,
    busy: needsBusy,
  } = useNeeds();
  const needs = needsSentence(items);
  // D-b8: a sentence that says nothing waits is drawn only from a read of what needs the user that
  // arrived. While that read has failed, the line says so in the pages' own shape, with Try again.
  const output = useStore($homeOutput);
  // One list the arrows walk across Today's output, what stops Atlas and the meetings (REDESIGN-R5
  // 3.3): from rest ArrowDown enters it.
  const {
    ref: walkRef,
    onKeyDown: walkKeys,
    onFocus: walkFocus,
  } = useRovingList<HTMLDivElement>({ fromRest: true });
  const today = useToday();
  const tight = useShorterThan(600);
  const next = today.next;
  // First run (REDESIGN-R5 14, R30): nothing connected and nothing today, Home is the orb, one
  // sentence and Connect email; while the first look runs, the orb at work and its words.
  const quiet = items.length === 0 && output !== "some";
  const firstRun = connectFirstRun(asksForMail, items.length, output)
    ? "connect"
    : quiet && discovery?.state === "investigating"
      ? "looking"
      : null;
  // Something stops Atlas: the invitation is the lit card's words (a tall window) or "Show me" at
  // the Stopping label (a short one), so the door line is not drawn (R41, bar 3.1).
  const stopped = needCounts(items).stops > 0;
  const orbState = items.length ? "alerting" : firstRun === "looking" ? "thinking" : "idle";
  const modelOff = useModelOff();
  // How to open the Stopping list's first row while it is shut (null once something is open).
  const [openFirst, setOpenFirst] = useState<(() => void) | null>(null);
  const onShut = (open: (() => void) | null) => setOpenFirst(() => open);
  // Home's one invitation, decided here alone (R74): the lit card's words, "Show me" at the
  // Stopping label while that list is shut, the door line while nothing stops Atlas, or none on
  // first run. The door line and the hint are drawn from it; the card prints its own words.
  // With the model off the door line asks what only the model answers, so it gives way; the
  // card's words and "Show me" are exact phrases, matched without the model (R31).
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
    // Needs you's head alone (Atlas stopped, else what waits on a yes); what else waits and the
    // money it puts in play are Needs you's to say (R41).
    needs?.head,
    next ? `${next.title || "A meeting"} at ${next.time}.` : null,
  ].filter(Boolean);

  return (
    <div
      data-home-invitation={invitation}
      className={cn(
        READ_COLUMN,
        "flex flex-col gap-8 pt-3 pb-24 max-[760px]:gap-6 max-[760px]:pt-4",
        // R127: under 600 px of window the head tightens so the first stopping row is wholly on
        // the first screen; the page's order is unchanged (N5).
        tight && "gap-5 pt-1 max-[760px]:gap-5 max-[760px]:pt-1",
      )}
    >
      <section
        data-first-run={firstRun ?? undefined}
        className={cn(
          "flex flex-col items-center gap-3 text-center",
          tight && "gap-1.5",
          firstRun && "mt-[14vh]",
        )}
      >
        {/* A-R19 (FIX-SPEC-AREAS): the orb sits on the greeting's line, 48 px (36 under 600 px of
            window), the pair centred; above the greeting only on first run, at 72. One layout in
            every other state, so the head never jumps when a stop arrives. Something waiting
            gathers the orb toward its find, as the mark does; at work while the first look runs;
            else it rests. */}
        {firstRun && <Orb size={72} state={orbState} />}
        <div className="flex w-full flex-col gap-1.5">
          <div data-home-head="" className="flex items-center justify-center gap-3.5">
            {!firstRun && <Orb size={tight ? 36 : 48} state={orbState} />}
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
                  ? // What stops Atlas is said in ink, as Needs you says it (R59).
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
                        : // With nothing today either, Home's empty state is this one line (R29).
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
        </div>
      </section>
      {/* First run has one purpose: no ask box, no doors, no sections. */}
      {/* Home prints the Compose keycaps once: on the door line, the lit card's words or "Show
          me" at the Stopping label, so the box shows none of its own (R41). */}
      {!firstRun && <AskBox rest={false} />}
      {invitation === "door" && <HomeSay />}
      <DiscoveryProgress state={discovery} />
      {/* Today's output and what stops Atlas, in A-R18's order; each drawn whenever it holds
          anything. Kept mounted on first run (hidden), so the first thing it finds takes Home out
          of it. */}
      <div
        ref={walkRef}
        onKeyDown={walkKeys}
        onFocus={walkFocus}
        hidden={!!firstRun}
        className="flex flex-col gap-8"
      >
        {/* A-R18 (FIX-SPEC-AREAS): what stops Atlas comes first whenever Atlas is stopped, then
            Today; with no stop it draws nothing, so Today is first. Only what holds Atlas's work
            up: the rest waits on Needs you (issue 76). Neither is drawn in a
            second place, so a stop coming or going leaves what the user has open in Today. */}
        <HomeNeeds onShut={onShut} showMe={invitation === "show-me" ? openFirst : null} />
        <HomeOutput />
        <HomeToday today={today} />
      </div>
    </div>
  );
}

/** What Home invites the user to say, once (R74). `none` only on first run (R30) and with the
 * model off and no lit card (R31). */
export type HomeInvitation = "card" | "show-me" | "door" | "none";

/** Under the ask box, the one sentence Home prints to say (bar 3.1, R41) while nothing stops
 * Atlas: the first starter Atlas wrote from the user's day, else "What did you do today?", asked
 * in a new chat (ESO-159). Unprinted, any question said goes to a new chat as well, so Home
 * registers no others. */
function HomeSay() {
  const today = useDayPhrase();
  return <SayHint say={[today]} className="-mt-3.5 justify-center" />;
}

/** One line of money under the greeting (the user, 2026-10-18; REDESIGN-R5 01): each book's mark,
 * word and figure and nothing else, what was realized this month once anything was, else what is
 * still in play; a book with nothing is left out. Each figure is the key to its breakdown on What
 * Atlas did. The group's name still says the whole line, answers included. */
function FinancialLines() {
  const summary = useFinancial();
  const answers = useTally()?.answers ?? 0;
  const navigator = useNavigator();
  const basis = summary ? moneyBasis(summary) : null;
  const books = basis
    ? (["grow", "save"] as const).filter((book) =>
        basis.figures.some((f) => f.book === book && f.amount_cents !== 0),
      )
    : [];
  if (!basis || !summary || books.length === 0) return null;
  const answered = `${answers} ${answers === 1 ? "answer" : "answers"}`;
  const said = [moneyLine(summary), answers ? answered : null].filter(Boolean);
  return (
    <p
      role="group"
      aria-label={said.join(" · ")}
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
    </p>
  );
}

/** The part of the day and the weekday a greeting is true of. */
const momentOf = (at: Date) => `${dayPartAt(at.getHours())} ${at.getDay()}`;

/** How often Home looks at the clock for a new part of the day or a new weekday. */
const CLOCK_MS = 60_000;

/** Home's greeting: one line drawn for this visit, waiting for the name so it never changes its
 * mind as it lands, and drawn again from the same place when the part of the day or the weekday
 * turns while Home stays open (it said "Good morning" all day, live 2026-10-22). A user new to
 * Atlas is welcomed to it once (`useFirstVisit`), and Home says neither until it knows which. */
function useGreeting(pending: boolean, name: string | null): string | null {
  // A review capture fixes the line (R60): the first true of the moment, so two taste sets'
  // shots differ in one thing only. Never in a packaged build (variant() is "a" there).
  const fixed = variant("greeting") === "b";
  const firstVisit = useFirstVisit();
  const [now, setNow] = useState(() => new Date());
  useEffect(
    () =>
      every(CLOCK_MS, () => {
        const at = new Date();
        setNow((was) => (momentOf(was) === momentOf(at) ? was : at));
      }),
    [],
  );
  // R124 (D8): one line per part of the day, kept across visits to Home until the part changes.
  const draw = fixed ? 0 : greetingDraw(momentOf(now));
  return pending || firstVisit === null ? null : homeGreeting(now, name, draw, firstVisit);
}

/** Whether Home welcomes the user as new to Atlas: only one this computer hasn't greeted who has
 * no chat with Atlas yet; null until that is known. Older builds never remembered greeting
 * anyone, so going by the computer alone welcomed every user who updated as new (review,
 * 2026-10-25). */
function useFirstVisit(): boolean | null {
  const greeted = useGreetedHere();
  const used = useHasHistory(!greeted);
  // Known once, for this visit: a chat started from Home doesn't turn its welcome into a return.
  const [first, setFirst] = useState<boolean | null>(greeted ? false : null);
  if (first === null && used !== undefined) setFirst(!used);
  useEffect(() => {
    if (first !== null) rememberGreeted();
  }, [first, used]);
  return first;
}

const HISTORY_KEY = ["home", "has-history"];

/** Whether the user has a chat with Atlas, asked of the engine only when `asking`, again whenever
 * it reconnects; undefined until it answers. */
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
