// One area's share of what the window already reads (FIX-SPEC-R6 S4): its needs, its acts, its
// routine suggestions, its apps, its starters and its money. `areaView` is the pure part, for the
// tests; `useArea` feeds it the queries the app already has. `useStoppedIn` reads only the needs,
// for the rail's pause mark.
import type { FinancialSummary, SkillView } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { useAreaFinancial } from "../../api/financial";
import { type Need, useNeeds } from "../../api/needs";
import { type RoutineSuggestion, useRoutineSuggestions } from "../../api/routines";
import { type TrailRecord, useTrail } from "../../api/trail";
import { useSkills } from "../../api/skills";
import { areaOfAct, areaOfConnector, areaOfNeed, areaOfSuggestion, stoppedIn } from "./area-of";
import { type AreaMoney, areaMoney } from "./area-money";
import { type AreaId, areaById, type ListedStarter, startersFor } from "./areas";

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

export interface AreaView {
  needs: Need[];
  /** What Atlas is stopped on here (Now, not held). */
  stopped: Need[];
  /** What is here ready for the user's yes. */
  ready: Need[];
  /** This area's acts on the Trail's first page, newest first. */
  acts: TrailRecord[];
  actsThisWeek: number;
  suggestions: RoutineSuggestion[];
  connected: Connector[];
  notConnected: Connector[];
  starters: ListedStarter[];
  money: AreaMoney | null;
}

export interface AreaReads {
  needs: readonly Need[];
  acts: readonly TrailRecord[];
  suggestions: readonly RoutineSuggestion[];
  connectors: readonly Connector[];
  skills: readonly Pick<SkillView, "id" | "name" | "enabled" | "problem">[];
  /** The area's own money (`financial.summary { area }`). */
  summary: FinancialSummary | null | undefined;
  now?: number;
}

export function areaView(id: AreaId, reads: AreaReads): AreaView {
  const area = areaById(id);
  const needs = reads.needs.filter((need) => !need.heldBy && areaOfNeed(need) === id);
  const acts = reads.acts.filter((record) => areaOfAct(record) === id);
  const since = (reads.now ?? Date.now()) - WEEK_MS;
  const mine = reads.connectors.filter((c) => areaOfConnector(c) === id);
  return {
    needs,
    stopped: needs.filter((need) => need.when === "now"),
    ready: needs.filter((need) => need.kind === "yes" && need.when !== "now"),
    acts,
    actsThisWeek: acts.filter((record) => record.at && Date.parse(record.at) >= since).length,
    suggestions: reads.suggestions.filter((s) => areaOfSuggestion(s.id) === id),
    connected: mine.filter((c) => c.status === "on" || c.status === "need"),
    notConnected: mine.filter((c) => c.status === "off"),
    starters: area ? startersFor(area, reads.skills, reads.connectors) : [],
    money: areaMoney(reads.summary),
  };
}

/** One area from the window's reads: the needs, the Trail's first page, the routine suggestions,
 * the connectors, the skills (`skill.list`, S6) and the area's money. `counted` once the needs and
 * the Trail's first page are read, so a count drawn from them is true. */
export function useArea(id: AreaId): AreaView & { counted: boolean } {
  const { items, loaded } = useNeeds();
  const connectors = useConnectors().data?.connectors ?? [];
  const trail = useTrail();
  const suggestions = useRoutineSuggestions().data ?? [];
  const skills = useSkills().data ?? [];
  const summary = useAreaFinancial(id);
  const view = areaView(id, {
    needs: items,
    connectors,
    acts: trail.data?.pages[0]?.records ?? [],
    suggestions,
    skills,
    summary,
  });
  return { ...view, counted: loaded && !trail.isPending };
}

/** How many things Atlas is stopped on in each area, from the needs alone (the rail). */
export function useStoppedIn(): (id: AreaId) => number {
  const { items, loaded } = useNeeds();
  return (id) => (loaded ? stoppedIn(id, items) : 0);
}
