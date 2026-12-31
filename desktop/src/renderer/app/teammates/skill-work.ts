// The line of work a skill is for: what groups it on the Skills tab, and the ink its tile is
// printed in. A skill Work offers as a start is its area's; the engine files the rest by kind, and
// its one broad kind ("Business & Research") is told apart here.
import type { SkillView } from "../../../contract/generated";
import type { Light } from "../../lib/lights";
import { areaLabel, BUSINESS } from "../work/areas";

const YOURS = "Your skills";
const SALES = areaLabel("sales");
const MARKETING = areaLabel("marketing");
const FINANCE = areaLabel("finance");
const OPERATIONS = areaLabel("operations");

/** Every group in its order, no two beside each other in one ink. */
const WORKS: readonly (readonly [work: string, light: Light])[] = [
  [YOURS, "dusk"],
  [SALES, "pine"],
  [MARKETING, "dawn"],
  [FINANCE, "night"],
  [OPERATIONS, "lake"],
  ["Research", "dusk"],
  ["Documents", "pine"],
  ["Design", "dawn"],
  ["Engineering", "night"],
  ["Product", "lake"],
  ["Hiring", "dusk"],
  ["Everyday", "pine"],
];

const STARTS: ReadonlyMap<string, string> = new Map(
  BUSINESS.flatMap((area) => area.starters.map(({ skill }) => [skill, area.label] as const)),
);

const BY_HAND: ReadonlyMap<string, string> = new Map(
  (
    [
      [
        SALES,
        "account-management account-research campaign campaign-review crm-work deal-management " +
          "playbook-account-signals proactive-sales reply-handling sales-enablement seller-context",
      ],
      [MARKETING, "smb-product-shots social-publishing"],
      [
        OPERATIONS,
        "contract-review customer-service file-hosting form-design marketplaces messaging " +
          "playbook-weekly-planner signature-workflow store-operations task-management",
      ],
      ["Design", "drawing-pictures frontend-design voice"],
      ["Engineering", "code-changes source-control"],
      ["Everyday", "media-library"],
    ] as const
  ).flatMap(([work, names]) => names.split(" ").map((name) => [name, work] as const)),
);

/** The engine's own kinds (`skill_guides.py`), by their first word. */
const BY_KIND: Readonly<Record<string, string>> = {
  sales: SALES,
  marketing: MARKETING,
  finance: FINANCE,
  operations: OPERATIONS,
  design: "Design",
  engineering: "Engineering",
  product: "Product",
  recruiting: "Hiring",
  documents: "Documents",
  everyday: "Everyday",
  personal: "Everyday",
  business: "Research",
  playbooks: "Research",
};

export function skillWork(skill: Pick<SkillView, "name" | "category">, yours: boolean): string {
  if (yours) return YOURS;
  const known = STARTS.get(skill.name) ?? BY_HAND.get(skill.name);
  if (known) return known;
  const kind = (skill.category ?? "").toLowerCase().split(/\W+/)[0] ?? "";
  return BY_KIND[kind] ?? OPERATIONS;
}

export const workLight = (work: string): Light =>
  WORKS.find(([name]) => name === work)?.[1] ?? "lake";

export const workPlace = (work: string): number => WORKS.findIndex(([name]) => name === work);

/** How many places on a thing's neighbours stand, whatever number of rows the window has. */
const REACH = 7;

/** The same things in nearly the same order, with no two near each other that wear one mark. */
export function apart<T>(things: readonly T[], markOf: (thing: T) => string): readonly T[] {
  const left = [...things];
  const placed: T[] = [];
  const marks: string[] = [];
  while (left.length > 0) {
    let best = 0;
    let far = -1;
    for (const [at, one] of left.entries()) {
      const last = marks.lastIndexOf(markOf(one));
      const away = last < 0 ? REACH : Math.min(REACH, marks.length - last - 1);
      if (away > far) [best, far] = [at, away];
      if (far === REACH) break;
    }
    for (const one of left.splice(best, 1)) {
      placed.push(one);
      marks.push(markOf(one));
    }
  }
  return placed;
}
