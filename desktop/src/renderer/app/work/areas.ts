// The work areas: the one table every area name in the desktop comes from.
import type { SkillView } from "../../../contract/generated";
import { type Connector, connectorId } from "../../api/connectors";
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
  title: string;
  /** A whole sentence, or the first words of one ending in a space. */
  say: string;
  /** True: `say` starts at once. False: it waits for the user to finish it. */
  whole: boolean;
  /** Where a whole `say` may stop on a key when it doesn't fit: prefixes of it, longest first. */
  ends?: readonly string[];
  /** Drawn as "Needs <app>" unless an app of this category is connected. */
  needs?: Category;
  /** A single connector id it needs, when one app and no other will do. */
  app?: string;
  /** Its own glyph; a start without one wears its kind's. */
  mark?: IconName;
  /** One of its area's `kinds`. */
  kind: string;
  /** Acts in another app: a press fills the box and waits for Return, never starting at once. */
  acts: boolean;
}

/** A kind of starter: a tab of `Start something`, and the mark for a start with none of its own. */
export interface StarterKind {
  id: string;
  word: string;
  mark: IconName;
}

export interface Area {
  id: AreaId;
  /** The rail's one word, also the page's h1. */
  label: string;
  /** Drawn on the rail and reachable by every door; false: built, drawn nowhere. */
  rail: boolean;
  icon: IconName;
  /** "in sales": the fold row and the map file only. */
  inWords: string;
  /** Other names the command menu finds it by. */
  also: readonly string[];
  /** Connector categories whose things belong here. */
  apps: readonly Category[];
  /** The page's one fixed sentence, or null. Null on every area. */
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
    ask: null,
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
    // The page prints no example sentence beside the keys: the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "people", word: "Find buyers", mark: "people" },
      { id: "outreach", word: "Outreach", mark: "mail" },
      { id: "deals", word: "Deals", mark: "deals" },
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
    // The page prints no example sentence beside the keys: the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "plans", word: "Plans", mark: "plan" },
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
    // The page prints no example sentence beside the keys: the box and the tiles invite.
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
    // The page prints no example sentence beside the keys: the box and the tiles invite.
    ask: null,
    kinds: [
      { id: "time", word: "Time", mark: "cal" },
      { id: "people", word: "People", mark: "people" },
      { id: "work", word: "Work", mark: "list" },
    ],
    starters: OPERATIONS_STARTERS,
  },
];

/** The areas on the rail, in table order; every list of areas reads this, not `AREAS`. */
export const DRAWN: readonly Area[] = AREAS.filter((area) => area.rail);

/** The business areas the Work page draws a card for and the rail lists first under Work: every
 * drawn area but Make, which has a page and pieces of its own. */
export const BUSINESS: readonly Area[] = DRAWN.filter((area) => area.id !== "make");

export function areaById(id: string): Area | null {
  return AREAS.find((area) => area.id === id) ?? null;
}

export function isAreaId(id: unknown): id is AreaId {
  return typeof id === "string" && AREAS.some((area) => area.id === id);
}

export function areaLabel(id: AreaId): string {
  return areaById(id)?.label ?? id;
}

export interface ListedStarter extends Starter {
  canRun: boolean;
  /** The app it waits on, by name, when it cannot run; null when it can. */
  needsName: string | null;
}

export const ANYTHING_MARK: IconName = "spark";

export const starterMark = (area: Pick<Area, "kinds">, starter: Starter): IconName =>
  starter.mark ?? area.kinds.find((kind) => kind.id === starter.kind)?.mark ?? ANYTHING_MARK;

type SkillState = Pick<SkillView, "id" | "name" | "enabled" | "problem">;

/** "a finance app": what a start waits on when the profile can connect none of that kind by
 * name. */
function anApp(category: Category): string {
  const name = categoryName(category);
  // "HR and recruiting" keeps its capitals.
  const said = /^[A-Z]{2}/.test(name) ? name : name.charAt(0).toLowerCase() + name.slice(1);
  return `${/^([aeiou]|HR)/.test(said) ? "an" : "a"} ${said} app`;
}

/** The engine's skill id is `<origin>:<path>` (`bundled:sales-inbox`), never the bare name. */
export const skillName = (skill: Pick<SkillView, "name">) => skill.name;

/** Of an area's starters (`rows`, area-starts.ts), the ones this profile can list, in their order:
 * only those whose skill is in
 * `skills`, enabled and with no problem. One that needs an app of a category no connected app is
 * of cannot run; its `needsName` is the first app of that category the profile can connect, else
 * the kind of app it is. One that needs a single app cannot run until that app is connected; one
 * whose app the profile does not offer at all is not listed. */
export function startersFor(
  rows: readonly Starter[],
  skills: readonly SkillState[],
  connectors: readonly Connector[],
): ListedStarter[] {
  const healthy = new Set(
    skills.filter((s) => s.enabled === true && s.problem === null).map(skillName),
  );
  const listed: ListedStarter[] = [];
  for (const starter of rows) {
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
        needsName: on ? null : (canConnect?.name ?? anApp(category)),
      });
      continue;
    }
    listed.push({ ...starter, canRun: true, needsName: null });
  }
  return listed;
}
