// The specialists the user can add: found by words, sorted by their line of work, and named.
import type {
  TeammateTemplatePluginView,
  TeammateTemplateSummaryView,
  TeammateView,
} from "../../../contract/generated";
import { iconOf, logoOf } from "../connectors";
import { markOf } from "../teammates/teammate-marks";
import { rosetteKind } from "../teammates/TeammatePortrait";

export function matchesTemplate(template: TeammateTemplateSummaryView, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    template.name.toLowerCase().includes(q) ||
    template.title.toLowerCase().includes(q) ||
    template.slug.toLowerCase().includes(q) ||
    template.description.toLowerCase().includes(q) ||
    template.creator_name.toLowerCase().includes(q) ||
    template.categories.some((category) => category.toLowerCase().includes(q)) ||
    template.plugins.some((plugin) => plugin.name.toLowerCase().includes(q))
  );
}

export function matchesMember(member: TeammateView, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    member.name.toLowerCase().includes(q) ||
    member.label.toLowerCase().includes(q) ||
    member.description.toLowerCase().includes(q)
  );
}

export function findMatchingMember(
  template: TeammateTemplateSummaryView,
  members: readonly TeammateView[],
): TeammateView | undefined {
  const bySlug = members.find((m) => m.template_slug === template.slug);
  if (bySlug) return bySlug;
  const target = template.name.trim().toLowerCase();
  return members.find((m) => m.name.trim().toLowerCase() === target);
}

/** The catalog's one category that names a publisher (`atlas/marketplace_templates`). */
export const PUBLISHER = "From Grok Bot Team";
const GENERAL = "General";

export function primaryCategory(template: TeammateTemplateSummaryView): string {
  for (const cat of template.categories) {
    if (cat !== PUBLISHER) return cat;
  }
  return GENERAL;
}

/** What a template brings, for the ear and the card's hover; its window gives its memories too. */
export function countsLine(template: TeammateTemplateSummaryView): string {
  const parts: string[] = [];
  if (template.skill_count > 0) {
    parts.push(`${template.skill_count} ${template.skill_count === 1 ? "skill" : "skills"}`);
  }
  if (template.routine_count > 0) {
    parts.push(
      `${template.routine_count} ${template.routine_count === 1 ? "routine" : "routines"}`,
    );
  }
  return parts.join(" · ") || primaryCategory(template);
}

/** The same people in nearly the same order, with no two side by side, or one over the other (they
 * stand two to a column), who wear one mark or one shape of rosette. */
function apart(
  templates: readonly TeammateTemplateSummaryView[],
): readonly TeammateTemplateSummaryView[] {
  const left = [...templates];
  const placed: TeammateTemplateSummaryView[] = [];
  while (left.length > 0) {
    const beside = [placed.at(-1), placed.at(-2)].flatMap((one) => (one ? [one] : []));
    const next = left.findIndex((one) =>
      beside.every(
        (other) =>
          markOf(one.avatar_color) !== markOf(other.avatar_color) &&
          rosetteKind(one.name) !== rosetteKind(other.name),
      ),
    );
    placed.push(...left.splice(Math.max(next, 0), 1));
  }
  return placed;
}

/** Everyone who can be added, by their line of work, the ones for anything at all last. */
export function byWork(
  templates: readonly TeammateTemplateSummaryView[],
  order: readonly string[],
) {
  const works = [...new Set([...order, ...templates.map(primaryCategory)])]
    .filter((one) => one !== PUBLISHER && one !== GENERAL)
    .concat(GENERAL);
  return works
    .map((name) => ({
      name,
      items: apart(templates.filter((template) => primaryCategory(template) === name)),
    }))
    .filter(({ items }) => items.length > 0);
}

/** The mark an app of a template wears, by its connector here or else by its name. */
export const markIdOf = (plugin: TeammateTemplatePluginView): string | undefined =>
  [plugin.atlas_connector_id ?? "", plugin.name.toLowerCase().replaceAll(/\W+/g, "")]
    .concat(plugin.name.toLowerCase().split(/\W+/)[0] ?? "")
    .find((one) => logoOf(one) || iconOf(one));
