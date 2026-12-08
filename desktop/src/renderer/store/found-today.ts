// Home's Today keeps a Finding it showed for the rest of the day; the one owner of its stored key.
import type { ExecutionCard } from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { dayKeyIn } from "../lib/time";
import { keep, readKept } from "./kept";

const KEY = "atlas.home.found-today";

interface FoundToday {
  /** The day kept, on the user's clock (YYYY-MM-DD). */
  day: string;
  /** Each Finding Home showed today, as it was last read. */
  found: Record<string, ExecutionCard>;
  /** The Findings the user opened today. */
  read: string[];
  /** The Findings the user set aside or dismissed today. */
  gone: string[];
}

let inWindow: FoundToday | null = null;

const isKeptCard = (value: unknown): value is ExecutionCard =>
  isRecord(value) && typeof value.id === "string" && typeof value.title === "string";

function load(zone: string | undefined, now: Date): FoundToday {
  const day = dayKeyIn(now, zone);
  if (inWindow?.day === day) return inWindow;
  const kept: unknown = readJson(readKept(KEY) ?? "null");
  const found: Record<string, ExecutionCard> = {};
  const read: string[] = [];
  const gone: string[] = [];
  if (isRecord(kept) && kept.day === day) {
    if (isRecord(kept.found))
      for (const [id, work] of Object.entries(kept.found)) if (isKeptCard(work)) found[id] = work;
    if (Array.isArray(kept.read))
      for (const id of kept.read) if (typeof id === "string") read.push(id);
    if (Array.isArray(kept.gone))
      for (const id of kept.gone) if (typeof id === "string") gone.push(id);
  }
  inWindow = { day, found, read, gone };
  return inWindow;
}

function save(state: FoundToday): void {
  inWindow = state;
  keep(KEY, JSON.stringify(state));
}

/** Today's Findings: `results`, and each Finding the user opened today that the engine no longer
 * lists, from the kept copy; one set aside or dismissed stays out, but for `leaving`. Writes the
 * copy when what is listed changed it. */
export function foundToday(
  listed: readonly ExecutionCard[],
  results: readonly ExecutionCard[],
  zone: string | undefined,
  now: Date,
  leaving: ExecutionCard | null = null,
): ExecutionCard[] {
  const state = load(zone, now);
  const changed = results.some(
    (work) => JSON.stringify(state.found[work.id]) !== JSON.stringify(work),
  );
  if (changed)
    save({
      ...state,
      found: { ...state.found, ...Object.fromEntries(results.map((work) => [work.id, work])) },
    });
  const engineHas = new Set(listed.map((work) => work.id));
  const kept = load(zone, now);
  const back = Object.values(kept.found).filter(
    (work) =>
      !engineHas.has(work.id) && kept.read.includes(work.id) && !kept.gone.includes(work.id),
  );
  const found = [...results, ...back];
  return leaving && !found.some((work) => work.id === leaving.id) ? [...found, leaving] : found;
}

/** The user set this Finding aside or dismissed it: the kept copy never brings it back. */
export function letGo(id: string, zone: string | undefined, now: Date = new Date()): void {
  const state = load(zone, now);
  if (!state.gone.includes(id)) save({ ...state, gone: [...state.gone, id] });
}

/** The user opened this Finding today: it is drawn at the read weight. */
export function readFinding(id: string, zone: string | undefined, now: Date = new Date()): void {
  const state = load(zone, now);
  if (!state.read.includes(id)) save({ ...state, read: [...state.read, id] });
}

export const findingRead = (id: string, zone: string | undefined, now: Date = new Date()) =>
  load(zone, now).read.includes(id);

/** Forget today's Findings, this window's copy and this computer's: at Sign out, and between
 * tests. */
export function forgetFoundToday(): void {
  inWindow = null;
  keep(KEY, null);
}
