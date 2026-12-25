// Does the order of Needs you let the user reach what has a real deadline before it lapses? Made-up
// busy days go through the app's own list (`needsOf`), worked from the top as a person would, and
// what lapsed unread is counted. Run from the repo root: bun evals/needs-you/queue.ts [--days=400]
import { writeFileSync } from "node:fs";
import type { ApprovalCard, CardUrgency } from "../../desktop/src/contract/generated";
import { type Need, needsOf } from "../../desktop/src/renderer/api/needs";
import { waitingPart } from "../../desktop/src/renderer/store/approvals";
import { PRICING_DRAFT } from "../../desktop/tests/renderer/fake-execution-reviews";

const arg = (name: string, fallback: string) =>
  process.argv.find((each) => each.startsWith(`--${name}=`))?.split("=")[1] ?? fallback;
const DAYS = Number(arg("days", "400"));
const OUT = arg("out", "");

const FROM = Number(arg("from", "1"));

const HOUR = 3600;
const PER_CARD = 90;
const MIDNIGHT = new Date(2026, 9, 17).getTime() / 1000;
const TOMORROW = MIDNIGHT + 24 * HOUR;

interface Visit {
  at: number;
  cards: number;
}

interface Waiting {
  id: string;
  proposed: number;
  cents: number;
  ends: number | null;
}

/** mulberry32: the same days every run. */
function random(seed: number): () => number {
  let state = seed >>> 0;
  return () => {
    state = (state + 0x6d2b79f5) >>> 0;
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) / 4294967296;
  };
}

/** A day's visits: the first between 8:30 and 11, one to three more by 6 pm, one the next morning,
 * each long enough for three to ten cards. */
function visitsOf(roll: () => number): Visit[] {
  const first = MIDNIGHT + (8.5 + roll() * 2.5) * HOUR;
  const later = Array.from(
    { length: 1 + Math.floor(roll() * 3) },
    () => first + HOUR + roll() * (MIDNIGHT + 18 * HOUR - first - HOUR),
  );
  const next = TOMORROW + (8.5 + roll() * 2) * HOUR;
  return [first, ...later.toSorted((a, b) => a - b), next].map((at) => ({
    at,
    cards: 3 + Math.floor(roll() * 8),
  }));
}

/** 14 to 36 waiting cards: two in five with an end in working hours, three of those five today;
 * under half with money behind them. */
function busyDay(seed: number): { cards: Waiting[]; visits: Visit[] } {
  const roll = random(seed);
  const visits = visitsOf(roll);
  const start = visits[0]?.at ?? MIDNIGHT;
  const count = 14 + Math.floor(roll() * 23);
  const cards = Array.from({ length: count }, (_, index) => {
    const proposed = start - roll() * 30 * HOUR;
    const cents = roll() < 0.45 ? Math.round(10 ** (2.7 + roll() * 2.3)) * 100 : 0;
    const today = start + 0.25 * HOUR + roll() * (MIDNIGHT + 18 * HOUR - start - 0.25 * HOUR);
    const tomorrow = TOMORROW + (8 + roll() * 9) * HOUR;
    const ends = roll() < 0.4 ? (roll() < 0.6 ? today : tomorrow) : null;
    return { id: `c${index}`, proposed, cents, ends };
  });
  return { cards, visits };
}

/** `urgency_for` in atlas/api/execution_reads.py: the engine's word for how soon. */
function urgencyOf(ends: number | null, now: number): CardUrgency {
  if (ends === null) return "whenever";
  if (ends - now <= 4 * HOUR) return "now";
  const day = (at: number) => new Date(at * 1000).toDateString();
  return day(ends) === day(now) ? "today" : "whenever";
}

function card(each: Waiting, now: number): ApprovalCard {
  return {
    ...structuredClone(PRICING_DRAFT),
    id: each.id,
    proposed_at: each.proposed,
    urgency: urgencyOf(each.ends, now),
    ends: each.ends === null ? null : { at: each.ends, why: "the meeting starts", by: "deadline" },
    value: each.cents
      ? {
          deal_id: `deal-${each.id}`,
          amount_cents: each.cents,
          currency: "USD",
          book: "grow",
          basis: "Deal",
          how: "Open deal",
          source: "HubSpot",
          by: "atlas",
        }
      : null,
  };
}

/** What the app gives the list as now (`useToday`): the day's start, so it moves once a day. */
const startOfDay = (now: number) => {
  const at = new Date(now * 1000);
  return new Date(at.getFullYear(), at.getMonth(), at.getDate());
};

type Pick = (left: readonly Waiting[], now: number) => string | undefined;

const app: Pick = (left, now) => {
  const [first]: Need[] = needsOf({
    waiting: left.map((each) => waitingPart(card(each, now))),
    stuck: [],
    works: [],
    now: startOfDay(now),
  });
  return first?.from === "approval" ? first.part.card.id : undefined;
};
/** The fewest lapses any order can have, near enough: always what ends soonest. */
const soonestEnd: Pick = (left) =>
  left.toSorted((a, b) => (a.ends ?? Infinity) - (b.ends ?? Infinity))[0]?.id;
/** The most money first any order can have. */
const mostMoney: Pick = (left) => left.toSorted((a, b) => b.cents - a.cents)[0]?.id;

function work({ cards, visits }: ReturnType<typeof busyDay>, pick: Pick) {
  let left = [...cards];
  let lapsed = 0;
  let lapsedCents = 0;
  let firstVisitCents = 0;
  let sameDayCents = 0;
  let now = 0;
  for (const [visit, { at, cards: most }] of visits.entries()) {
    now = Math.max(now, at);
    for (let done = 0; done < most; done += 1) {
      for (const gone of left.filter((each) => each.ends !== null && each.ends <= now)) {
        lapsed += 1;
        lapsedCents += gone.cents;
      }
      left = left.filter((each) => each.ends === null || each.ends > now);
      const id = pick(left, now);
      if (id === undefined) break;
      const taken = left.find((each) => each.id === id);
      left = left.filter((each) => each.id !== id);
      if (visit === 0) firstVisitCents += taken?.cents ?? 0;
      if (now < TOMORROW) sameDayCents += taken?.cents ?? 0;
      now += PER_CARD;
    }
  }
  return { lapsed, lapsedCents, firstVisitCents, sameDayCents };
}

function score(pick: Pick) {
  const days = Array.from({ length: DAYS }, (_, seed) => work(busyDay(FROM + seed), pick));
  const mean = (of: (day: (typeof days)[number]) => number) =>
    days.reduce((sum, day) => sum + of(day), 0) / days.length;
  return {
    lapsed_per_day: Number(mean((day) => day.lapsed).toFixed(3)),
    days_with_a_lapse: Number(mean((day) => (day.lapsed ? 1 : 0)).toFixed(3)),
    dollars_lapsed_per_day: Math.round(mean((day) => day.lapsedCents) / 100),
    dollars_reached_first_visit: Math.round(mean((day) => day.firstVisitCents) / 100),
    dollars_reached_same_day: Math.round(mean((day) => day.sameDayCents) / 100),
  };
}

const waitingWithAnEnd =
  Array.from({ length: DAYS }, (_, seed) =>
    busyDay(FROM + seed).cards.filter((each) => each.ends !== null),
  ).reduce((sum, day) => sum + day.length, 0) / DAYS;
const result = {
  days: DAYS,
  cards_with_an_end_per_day: Number(waitingWithAnEnd.toFixed(2)),
  app: score(app),
  soonest_end_first: score(soonestEnd),
  most_money_first: score(mostMoney),
};
console.log(JSON.stringify(result, null, 2));
if (OUT) writeFileSync(OUT, `${JSON.stringify(result, null, 2)}\n`);
