// The work areas (FIX-SPEC-R6 S1): the one table every area name in the desktop comes from. The
// rail, the pages, the command menu, the phrases, the links and the Go menu read `DRAWN`: an area
// is drawn only while `rail` is true, which is all five today (R208, reversing R158). Where the
// engine cannot yet place work in an area (V29), its page says it has nothing to show
// there, which can never be false (R162).
// Starters are words a test proves start a kind of work (ruling 1): each `say` is word for word,
// in order, from a request in evals/skill_picking/cases.json whose expected skills include the
// starter's skill (tests/renderer/work-starters-proven.test.ts is the gate). When the engine
// serves areas and starters (engine asks 1 and 2) this table becomes the fallback. FIX-SPEC-AREAS
// 8.2 grows it to 50 rows on that rule alone, each with its kind (the tabs of `Start something`) and
// whether it acts in another app (RULINGS-AREAS S-6: such a starter fills the box and waits for
// Return). The rows themselves are in `area-starters.ts`, split out to keep this file under its
// limit; every `app` id there is a connector id of the engine's `connector.list`
// (atlas/api/connectors.py), checked 2026-11-13.
import type { SkillView } from "../../../contract/generated";
import type { Connector } from "../../api/connectors";
import type { IconName } from "../../components/icon";
import { type Category, categoryName, connectorCategory } from "../connectors";
import {
  FINANCE_STARTERS,
  MARKETING_STARTERS,
  OPERATIONS_STARTERS,
  SALES_STARTERS,
} from "./area-starters";

export type AreaId = "make" | "sales" | "marketing" | "finance" | "operations";

/** Words a test proves start a kind of work Atlas does. */
export interface Starter {
  /** Stable: the id of the skill it rests on. */
  id: string;
  /** Must be in `skill.list`, enabled, with no problem, or it is not drawn. */
  skill: string;
  /** What the user gets, a few words. */
  title: string;
  /** A whole sentence, or the first words of one ending in a space. */
  say: string;
  /** True: `say` starts at once. False: it waits for the user to finish it. */
  whole: boolean;
  /** Where a whole `say` may stop on a key when it does not fit, longest first: each the row's own
   * words from the first, stopped where a phrase closes (DESIGN-ROUND-START-TILES 7.1, ruling 3). */
  ends?: readonly string[];
  /** Drawn as "Needs <app>" unless an app of this category is connected. */
  needs?: Category;
  /** A single connector id it needs, when one app and no other will do. */
  app?: string;
  /** Its own glyph from the app's icon set (DESIGN-ROUND-START-TILES 2.6, as 7.3 restates it); a
   * start without one wears its kind's. */
  mark?: IconName;
  /** Its kind, one of its area's `kinds` (FIX-SPEC-AREAS 8.2). */
  kind: string;
  /** It acts in another app (adds, sends, writes, makes files there): pressed, it fills the box
   * and waits for Return, never starting on the press (RULINGS-AREAS S-6). */
  acts: boolean;
}

/** A kind of starter on an area's page: a tab of `Start something`, and the mark a start of it
 * wears when it has none of its own (DESIGN-ROUND-START-TILES 2.2, 7.3). */
export interface StarterKind {
  id: string;
  word: string;
  mark: IconName;
}

export interface Area {
  id: AreaId;
  /** The rail's one word, also the page's h1. */
  label: string;
  /** Drawn on the rail and reachable by every door (R208). False: built, drawn nowhere. */
  rail: boolean;
  icon: IconName;
  /** "in sales": the fold row and the map file only (R162: the account says "here"). */
  inWords: string;
  /** Other names the command menu finds it by. */
  also: readonly string[];
  /** Connector categories whose things belong here. */
  apps: readonly Category[];
  /** Routine suggestion ids that belong here (atlas/store/routine_suggestions.py). */
  suggestions: readonly string[];
  /** The page's one fixed sentence, or null. Null on every area since FIX-SPEC-AREAS A-R3. */
  ask: string | null;
  /** The kinds its starters are of, in tab order. */
  kinds: readonly StarterKind[];
  starters: readonly Starter[];
}

export const AREAS: readonly Area[] = [
  {
    id: "make",
    label: "Make",
    rail: true,
    icon: "pen",
    inWords: "in Make",
    also: ["visuals", "creative", "assets", "images", "pictures", "design", "decks"],
    apps: ["design"],
    suggestions: [],
    ask: null,
    // Make's kinds are its starters (S11).
    kinds: [],
    starters: [],
  },
  {
    id: "sales",
    label: "Sales",
    rail: true,
    icon: "sales",
    inWords: "in sales",
    also: ["outreach", "prospecting", "pipeline", "campaigns", "deals", "crm"],
    apps: ["sales"],
    suggestions: [
      "deals-gone-cold",
      "replies-i-owe",
      "weekly-pipeline-read",
      "overnight-prospecting",
      "account-news",
      "companies-to-contact",
    ],
    // The page prints no example sentence beside the keys (A-R3): the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "people", word: "People", mark: "people" },
      { id: "outreach", word: "Outreach", mark: "mail" },
      { id: "deals", word: "Deals", mark: "trend" },
      { id: "calls", word: "Calls", mark: "phone" },
    ],
    starters: SALES_STARTERS,
  },
  {
    id: "marketing",
    label: "Marketing",
    rail: true,
    icon: "marketing",
    inWords: "in marketing",
    also: ["ads", "content", "social", "launch", "competitors", "seo"],
    apps: ["marketing"],
    suggestions: [],
    // The page prints no example sentence beside the keys (A-R3): the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "plans", word: "Plans", mark: "flag" },
      { id: "content", word: "Content", mark: "doc" },
      { id: "reads", word: "Reads", mark: "eye" },
    ],
    starters: MARKETING_STARTERS,
  },
  {
    id: "finance",
    label: "Finance",
    rail: true,
    icon: "finance",
    inWords: "in finance",
    also: ["invoices", "cash", "spend", "payments", "subscriptions", "books"],
    apps: ["finance"],
    suggestions: ["renewals-closing-soon", "weekly-money-read"],
    // The page prints no example sentence beside the keys (A-R3): the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "cash", word: "Cash", mark: "trend" },
      { id: "books", word: "Books", mark: "list" },
      { id: "spend", word: "Spend", mark: "card" },
    ],
    starters: FINANCE_STARTERS,
  },
  {
    id: "operations",
    label: "Operations",
    rail: true,
    icon: "ops",
    inWords: "in operations",
    also: ["ops", "contracts", "vendors", "hiring", "events", "tasks", "scheduling"],
    apps: ["productivity", "operations", "support", "hr"],
    suggestions: ["brief-before-meetings", "manager-one-on-one-prep"],
    // The page prints no example sentence beside the keys (A-R3): the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "time", word: "Time", mark: "cal" },
      { id: "people", word: "People", mark: "people" },
      { id: "work", word: "Work", mark: "list" },
    ],
    starters: OPERATIONS_STARTERS,
  },
];

/** The areas drawn on the rail and reachable by any door, in table order (R208). Every surface
 * that lists areas reads this, never `AREAS`. */
export const DRAWN: readonly Area[] = AREAS.filter((area) => area.rail);

/** The business areas the Work page draws a card for and the rail lists first under Work: every
 * drawn area but Make, which has a page and pieces of its own. */
export const BUSINESS: readonly Area[] = DRAWN.filter((area) => area.id !== "make");

/** The rail's row to the page of every area, drawn only once a sixth area is drawn (S2). It is
 * not a sidebar row in the app map until then; the day it is drawn, it needs one. */
export const MORE_ROW = { label: "More", icon: "more" } as const satisfies {
  label: string;
  icon: IconName;
};

export function areaById(id: string): Area | null {
  return AREAS.find((area) => area.id === id) ?? null;
}

export function isAreaId(id: unknown): id is AreaId {
  return typeof id === "string" && AREAS.some((area) => area.id === id);
}

export function areaLabel(id: AreaId): string {
  return areaById(id)?.label ?? id;
}

/** A starter the profile can list: whether it can run now, and if not, the app it waits on. */
export interface ListedStarter extends Starter {
  canRun: boolean;
  /** The app it waits on, by name, when it cannot run; null when it can. */
  needsName: string | null;
}

/** The glyph `Anything` wears in the start key's menu, and a starter of no known kind. */
export const ANYTHING_MARK: IconName = "spark";

/** The glyph a starter wears on its tile, its chip and its row in the start key's menu: its own,
 * else its kind's (DESIGN-ROUND-START-TILES 2.2). */
export const starterMark = (area: Pick<Area, "kinds">, starter: Starter): IconName =>
  starter.mark ?? area.kinds.find((kind) => kind.id === starter.kind)?.mark ?? ANYTHING_MARK;

type SkillState = Pick<SkillView, "id" | "name" | "enabled" | "problem">;

/** The name a starter's `skill` matches: the skill's own name. The engine's id is
 * `<origin>:<path>` (`bundled:sales-inbox`, atlas/skills/catalog.py), never the bare name. */
export const skillName = (skill: Pick<SkillView, "name">) => skill.name;

const connectorId = (c: Connector) => c.connector ?? c.id;

/** The area's starters this profile can list, in table order: only those whose skill is in
 * `skills`, enabled and with no problem. One that needs an app of a category no connected app is
 * of cannot run; its `needsName` is the first app of that category the profile can connect, else
 * the category's name. One that needs a single app cannot run until that app is connected; one
 * whose app the profile does not offer at all is not listed. */
export function startersFor(
  area: Area,
  skills: readonly SkillState[],
  connectors: readonly Connector[],
): ListedStarter[] {
  const healthy = new Set(
    skills.filter((s) => s.enabled === true && s.problem === null).map(skillName),
  );
  const listed: ListedStarter[] = [];
  for (const starter of area.starters) {
    if (!healthy.has(starter.skill)) continue;
    if (starter.app) {
      const mine = connectors.filter((c) => connectorId(c) === starter.app);
      if (!mine.length) continue;
      const on = mine.some((c) => c.status === "on");
      listed.push({ ...starter, canRun: on, needsName: on ? null : (mine[0]?.name ?? null) });
      continue;
    }
    if (starter.needs) {
      const category = starter.needs;
      const ofIt = connectors.filter((c) => connectorCategory(c) === category);
      const on = ofIt.some((c) => c.status === "on");
      const canConnect = ofIt.find((c) => c.status === "off");
      listed.push({
        ...starter,
        canRun: on,
        needsName: on ? null : (canConnect?.name ?? categoryName(category)),
      });
      continue;
    }
    listed.push({ ...starter, canRun: true, needsName: null });
  }
  return listed;
}
