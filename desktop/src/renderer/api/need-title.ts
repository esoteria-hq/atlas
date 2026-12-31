// What a waiting card is called in a list: short, and what it is about first. Who it is from and
// what it does stand beside it (its app's logo, a face, its tag), so the title doesn't say them
// again.
import type { ApprovalCard } from "../../contract/generated";

/** "Priya" for priya@acme.com; null where an address names nobody ("info@", "p.shah2@"). */
function firstIn(address: string | undefined): string | null {
  const local = address?.split("@")[0]?.split(/[._-]/)[0] ?? "";
  const role = /^(info|sales|support|hello|team|admin|billing|contact|no)$/i;
  if (!/^[a-z]{2,}$/i.test(local) || role.test(local)) return null;
  return local.charAt(0).toUpperCase() + local.slice(1).toLowerCase();
}

/** What the card is about, from its own fields; null where they don't say it better. */
function aboutOf({ kind, body }: ApprovalCard): string | null {
  if (body.kind !== kind) return null;
  if (body.kind === "email.send") return body.email.subject.trim() || null;
  if (body.kind === "calendar.change") {
    const { action, title, attendees } = body.calendar;
    if (action !== "create" || !title.trim()) return null;
    const [first, ...rest] = attendees;
    const who = firstIn(first);
    if (!who) return title.trim();
    return `${title.trim()} with ${who}${rest.length > 0 ? ` and ${rest.length} more` : ""}`;
  }
  if (body.kind === "crm.change") {
    const { name, changes, stages } = body.crm;
    const stage = changes.find((one) => stages.includes(one.new));
    if (name && stage) return `${name} to ${stage.new}`;
  }
  return null;
}

/** The one short title a waiting card shows, its whole one still its name: the engine's own for
 * a row, else what it is about. */
export const shortTitle = (card: ApprovalCard): string =>
  card.row_title || aboutOf(card) || card.heading || card.summary;
