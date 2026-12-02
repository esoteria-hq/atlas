// One area's share of what the window already reads (FIX-SPEC-R6 S4): its needs, its acts, its
// routine suggestions, its apps, its starters and its money. `areaView` is the pure part, for the
// tests; `useArea` feeds it the queries the app already has. `useStoppedIn` reads only the needs
// (and the connectors that name their apps), for the rail's pause mark.
import type { FinancialSummary, SkillView } from "../../../contract/generated";
import { type Connector, useConnectors } from "../../api/connectors";
import { useFinancial } from "../../api/financial";
import { type Need, useNeeds } from "../../api/needs";
import { type RoutineSuggestion, useRoutineSuggestions } from "../../api/routines";
import { type TrailRecord, useTrail } from "../../api/trail";
import { useCampaigns } from "../../api/campaigns";
import { useSkills } from "../../api/skills";
import {
  type AreaInputs,
  areaOfAct,
  areaOfConnector,
  areaOfNeed,
  areaOfSuggestion,
  stoppedIn,
} from "./area-of";
import { actKey, type AreaMoney, areaMoney, needKeys } from "./area-money";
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

export interface AreaReads extends AreaInputs {
  needs: readonly Need[];
  acts: readonly TrailRecord[];
  suggestions: readonly RoutineSuggestion[];
  skills: readonly Pick<SkillView, "id" | "name" | "enabled" | "problem">[];
  summary: FinancialSummary | null | undefined;
  now?: number;
}

/** Which area each card and Trail record's money key is placed in (S23's `placed`). */
export function placedKeys(reads: AreaReads): Map<string, AreaId> {
  const placed = new Map<string, AreaId>();
  for (const need of reads.needs) {
    const area = areaOfNeed(need, reads);
    if (area) for (const key of needKeys(need)) if (!placed.has(key)) placed.set(key, area);
  }
  for (const record of reads.acts) {
    const area = areaOfAct(record, reads);
    const key = actKey(record);
    if (area && key && !placed.has(key)) placed.set(key, area);
  }
  return placed;
}

export function areaView(id: AreaId, reads: AreaReads): AreaView {
  const area = areaById(id);
  const needs = reads.needs.filter((need) => !need.heldBy && areaOfNeed(need, reads) === id);
  const acts = reads.acts.filter((record) => areaOfAct(record, reads) === id);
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
    money: areaMoney(id, reads.summary, placedKeys(reads)),
  };
}

/** One area from the window's reads: the needs, the Trail's first page, the routine suggestions,
 * the connectors, the skills (`skill.list`, S6), the money and the campaigns' chats. `counted`
 * once the needs and the Trail's first page are read, so a count drawn from them is true. */
export function useArea(id: AreaId): AreaView & { counted: boolean } {
  const { items, loaded } = useNeeds();
  const connectors = useConnectors().data?.connectors ?? [];
  const trail = useTrail();
  const suggestions = useRoutineSuggestions().data ?? [];
  const skills = useSkills().data ?? [];
  const summary = useFinancial();
  const campaigns = useCampaigns().data ?? [];
  const view = areaView(id, {
    needs: items,
    connectors,
    campaignSessions: new Set(campaigns.map((c) => c.session_id)),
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
  const connectors = useConnectors().data?.connectors ?? [];
  return (id) => (loaded ? stoppedIn(id, items, { connectors }) : 0);
}
