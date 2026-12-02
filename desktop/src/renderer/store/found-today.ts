// Home's Today keeps a Finding it showed for the rest of the day (RULINGS-R5-VERDICT R116): read,
// it stays at the read weight and is counted, as a read document and a read Result are (R104). The
// engine leaves a result card out of `execution.list` once its working day or its own moment ends
// (`execution_attention.faded`); Home then draws the row from the copy it kept here. Kept in
// localStorage for today only, a per-viewer convenience: a window whose storage is blocked keeps
// the copy for this window alone. The one owner of its key (stored-values.json).
import type { ExecutionCard } from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";
import { keep, readKept } from "./kept";

const KEY = "atlas.home.found-today";

interface FoundToday {
  /** The day kept, as this computer's calendar says it (YYYY-MM-DD). */
  day: string;
  /** Each Finding Home showed today, as it was last read. */
  found: Record<string, ExecutionCard>;
  /** The Findings the user opened today. */
  read: string[];
  /** The Findings the user set aside or dismissed today. */
  gone: string[];
}

const dayOf = (now: Date) =>
  `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;

let inWindow: FoundToday | null = null;

/** A Finding as this module kept it: written from `execution.list`, so read back as one. */
const isKeptCard = (value: unknown): value is ExecutionCard =>
  isRecord(value) && typeof value.id === "string" && typeof value.title === "string";

function load(now: Date): FoundToday {
  const day = dayOf(now);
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

/** Today's Findings: `results` (what the engine's read gives Home), and each Finding the user
 * opened today that the engine no longer lists at all (its working day ended), from the kept copy.
 * One the engine still lists but Home leaves out (decided, acted on) stays out, and so does one the
 * user set aside or dismissed (`letGo`), but for `leaving`, the one just dismissed, which keeps its
 * place while it asks why (store/dismiss-reasons.ts). Writes the copy when what is listed changed
 * it. */
export function foundToday(
  listed: readonly ExecutionCard[],
  results: readonly ExecutionCard[],
  now: Date,
  leaving: ExecutionCard | null = null,
): ExecutionCard[] {
  const state = load(now);
  const changed = results.some(
    (work) => JSON.stringify(state.found[work.id]) !== JSON.stringify(work),
  );
  if (changed)
    save({
      ...state,
      found: { ...state.found, ...Object.fromEntries(results.map((work) => [work.id, work])) },
    });
  const engineHas = new Set(listed.map((work) => work.id));
  const kept = load(now);
  const back = Object.values(kept.found).filter(
    (work) =>
      !engineHas.has(work.id) && kept.read.includes(work.id) && !kept.gone.includes(work.id),
  );
  const found = [...results, ...back];
  return leaving && !found.some((work) => work.id === leaving.id) ? [...found, leaving] : found;
}

/** The user set this Finding aside or dismissed it: the kept copy never brings it back. */
export function letGo(id: string, now: Date = new Date()): void {
  const state = load(now);
  if (!state.gone.includes(id)) save({ ...state, gone: [...state.gone, id] });
}

/** The user opened this Finding today: it is drawn at the read weight. */
export function readFinding(id: string, now: Date = new Date()): void {
  const state = load(now);
  if (!state.read.includes(id)) save({ ...state, read: [...state.read, id] });
}

/** Whether the user opened this Finding today. */
export const findingRead = (id: string, now: Date = new Date()) => load(now).read.includes(id);

/** For tests: forget the copy held in this window. */
export function forgetFoundToday(): void {
  inWindow = null;
}
