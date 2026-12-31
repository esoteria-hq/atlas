// One area's share of what the window already reads: its needs, its acts, its routine suggestions,
// its apps, its starters and its money. `areaView` is the pure part, for the tests; `useArea` and
// `useAreas` (the Work page's four) feed it the queries the app already has. `useAreaNeeds` reads
// only the needs, for the rail's counts and pause marks.
import type { FinancialSummary, SkillView } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { useAreaFinancial, useFinancial } from "../../api/financial";
import { type Need, useNeeds } from "../../api/needs";
import { type RoutineSuggestion, useRoutineSuggestions } from "../../api/routines";
import { type TrailEntry, useTrail } from "../../api/trail";
import { useSkills } from "../../api/skills";
import { useNow } from "../../lib/use-now";
import { areaOfAct, areaOfConnector, areaOfSuggestion, needsIn } from "./area-of";
import { type AreaMoney, areaMoney } from "./area-money";
import { useEveryAreaStarts } from "./area-starts";
import {
  type AreaId,
  areaById,
  BUSINESS,
  type ListedStarter,
  type Starter,
  startersFor,
} from "./areas";

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** The most need rows an area page shows; its board leaves those out. */
export const MOST_NEEDS = 6;

export interface AreaView {
  needs: Need[];
  /** What Atlas is stopped on here (`Need.stops`, not held). */
  stopped: Need[];
  ready: Need[];
  /** This area's acts on the Trail's first page, newest first. */
  acts: TrailEntry[];
  actsThisWeek: number;
  suggestions: RoutineSuggestion[];
  connected: Connector[];
  notConnected: Connector[];
  starters: ListedStarter[];
  money: AreaMoney | null;
}

export interface AreaReads {
  needs: readonly Need[];
  acts: readonly TrailEntry[];
  suggestions: readonly RoutineSuggestion[];
  connectors: readonly Connector[];
  skills: readonly Pick<SkillView, "id" | "name" | "enabled" | "problem">[];
  /** An area's starts, the engine's once it answers; the table's when absent. */
  startsOf?: (id: AreaId) => readonly Starter[];
  /** The area's own money (`financial.summary { area }`). */
  summary: FinancialSummary | null | undefined;
  now: number;
}

export function areaView(id: AreaId, reads: AreaReads): AreaView {
  const area = areaById(id);
  const needs = needsIn(id, reads.needs);
  const acts = reads.acts.filter((record) => areaOfAct(record) === id);
  const since = reads.now - WEEK_MS;
  const mine = reads.connectors.filter((c) => areaOfConnector(c) === id);
  return {
    needs,
    stopped: needs.filter((need) => need.stops),
    ready: needs.filter((need) => need.kind === "yes" && !need.stops),
    acts,
    actsThisWeek: acts.filter((record) => record.at && Date.parse(record.at) >= since).length,
    suggestions: reads.suggestions.filter((s) => areaOfSuggestion(s) === id),
    connected: mine.filter((c) => c.status === "on" || c.status === "need"),
    notConnected: mine.filter((c) => c.status === "off"),
    starters: area
      ? startersFor(reads.startsOf?.(id) ?? area.starters, reads.skills, reads.connectors)
      : [],
    money: areaMoney(reads.summary),
  };
}

/** Every area's reads but money: the needs, the Trail's first page, the routine suggestions, the
 * connectors and the skills (`skill.list`). `counted` once the needs and the Trail's first
 * page are read, so a count drawn from them is true. */
function useAreaReads(): { reads: Omit<AreaReads, "summary">; counted: boolean } {
  const { items, bothListsRead } = useNeeds();
  const connectors = useConnectors().data?.connectors ?? [];
  const trail = useTrail();
  const suggestions = useRoutineSuggestions().data ?? [];
  const skills = useSkills().data ?? [];
  const startsOf = useEveryAreaStarts(BUSINESS);
  const now = useNow(60_000);
  return {
    reads: {
      now,
      startsOf: (id) => {
        const area = areaById(id);
        return area ? startsOf(area).starters : [];
      },
      needs: items,
      connectors,
      acts: trail.data?.pages[0]?.records ?? [],
      suggestions,
      skills,
    },
    counted: bothListsRead && !trail.isPending,
  };
}

/** One area from the window's reads and its own money. */
export function useArea(id: AreaId): AreaView & { counted: boolean } {
  const { reads, counted } = useAreaReads();
  const own = useAreaFinancial(id);
  const all = useFinancial();
  // Finance keeps the books of them all, so it says the whole; any other area only its own.
  const summary = id === "finance" ? all : own;
  return { ...areaView(id, { ...reads, summary }), counted };
}

/** Several areas from one pass over the window's reads, in the order asked: the Work page's,
 * which says no area's money. */
export function useAreas(ids: readonly AreaId[]): { views: AreaView[]; counted: boolean } {
  const { reads, counted } = useAreaReads();
  return { views: ids.map((id) => areaView(id, { ...reads, summary: null })), counted };
}

/** What needs the user in each area, by the area page's own rule, from the needs alone (the
 * rail): nothing until the needs are read. */
export function useAreaNeeds(): (id: AreaId) => Need[] {
  const { items, bothListsRead } = useNeeds();
  return (id) => (bothListsRead ? needsIn(id, items) : []);
}
