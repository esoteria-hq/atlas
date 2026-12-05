// Card groups: the cards the engine gives one `group` (the same kind of
// action, in one account, from one chat or piece of work) are drawn as one card wherever they are
// listed: Needs you and Home count and show it once, and a chat reply draws it in place of them.
import type { ApprovalCard, GroupKind } from "../../contract/generated";
import type { CardPart } from "../store/chat";
import { failedBeforeOf } from "../app/approvals/failed-before-mark";

/** Each kind's words: one of it and many, what waits on them, what became of them, and its
 * group's yes. */
const WORDS: Record<
  GroupKind,
  { one: string; many: string; waiting: string; went: string; yes: "Send" | "Allow" }
> = {
  "email.send": { one: "email", many: "emails", waiting: "to send", went: "sent", yes: "Send" },
  "slack.send": {
    one: "Slack message",
    many: "Slack messages",
    waiting: "to send",
    went: "sent",
    yes: "Send",
  },
  "imessage.send": { one: "text", many: "texts", waiting: "to send", went: "sent", yes: "Send" },
  "browser.send": { one: "page", many: "pages", waiting: "to send", went: "sent", yes: "Send" },
  "calendar.change": {
    one: "calendar change",
    many: "calendar changes",
    waiting: "to make",
    went: "made",
    yes: "Send",
  },
  "crm.change": {
    one: "CRM change",
    many: "CRM changes",
    waiting: "to allow",
    went: "made",
    yes: "Allow",
  },
  "notes.append": {
    one: "note addition",
    many: "note additions",
    waiting: "to allow",
    went: "made",
    yes: "Allow",
  },
  "tool.action": {
    one: "change",
    many: "changes",
    waiting: "to allow",
    went: "made",
    yes: "Allow",
  },
  "auto_review.action": {
    one: "action",
    many: "actions",
    waiting: "to allow",
    went: "taken",
    yes: "Allow",
  },
};

/** The most cards one press decides (`approval.decide_all`'s limit): a bigger group's keys
 * decide its first this many, and the rest wait for the next press. */
export const MOST_IN_A_PRESS = 50;

const isGroupKind = (kind: string): kind is GroupKind => Object.hasOwn(WORDS, kind);

const wordsOf = (card: ApprovalCard) =>
  isGroupKind(card.kind) ? WORDS[card.kind] : WORDS["auto_review.action"];

const going = (part: CardPart) => part.deciding || part.card.status === "sending";

/** The cards of `parts` drawn as one card, by group, in their order: two or more sharing a group. A
 * card returned after its yes failed is never in a group, so one press never sends it unawares. */
export function cardGroups(parts: readonly CardPart[]): Map<string, CardPart[]> {
  const byGroup = new Map<string, CardPart[]>();
  for (const part of parts) {
    const group = part.card.group;
    if (!group || failedBeforeOf(part.card)) continue;
    byGroup.set(group, [...(byGroup.get(group) ?? []), part]);
  }
  return new Map(
    [...byGroup].filter(([, members]) => {
      const waiting = members.filter((part) => part.card.status === "pending").length;
      return members.length > 1 && !(waiting === 1 && !members.some(going));
    }),
  );
}

/** The group `part` is drawn in, of those `cardGroups` drew; none for a card it left out, such as
 * one returned after its yes failed, which is its own card even while the rest of its group are
 * still one. Every place that draws groups asks this, never the group id alone. */
export function groupOf(
  groups: ReadonlyMap<string, CardPart[]>,
  part: CardPart,
): CardPart[] | undefined {
  const group = part.card.group ? groups.get(part.card.group) : undefined;
  return group?.includes(part) ? group : undefined;
}

/** Of the groups `cardGroups` draws for each reply's cards, in the chat's order, the newest one
 * with a card still waiting and not on its way: the one a chat lights. Null when none waits. */
export function latestWaitingGroup(replies: readonly (readonly CardPart[])[]): string | null {
  let latest: string | null = null;
  for (const parts of replies)
    for (const [group, members] of cardGroups(parts))
      if (members.some((part) => part.card.status === "pending" && !part.deciding)) latest = group;
  return latest;
}

/** The group's heading: how many of what, counting the cards still waiting when any do, else
 * what became of them all when it was the same ("3 emails sent", "3 emails dismissed"). */
export function groupTitle(parts: readonly CardPart[]): string {
  const [first] = parts;
  if (!first) return "";
  const words = wordsOf(first.card);
  const count = (n: number) => `${n} ${n === 1 ? words.one : words.many}`;
  const waiting = parts.filter((part) => part.card.status === "pending").length;
  if (waiting) return `${count(waiting)} ${words.waiting}`;
  const ended = new Set(parts.map((part) => part.card.status));
  const all = ended.size === 1 ? first.card.status : null;
  const said = all === "sent" ? ` ${words.went}` : all === "dismissed" ? " dismissed" : "";
  return `${count(parts.length)}${said}`;
}

/** The group's keys: its yes for `count` cards ("Send all 3", "Allow all 3") and its no. */
export function groupKeys(card: ApprovalCard, count: number): { yes: string; no: string } {
  const { yes } = wordsOf(card);
  return { yes: `${yes} all ${count}`, no: yes === "Allow" ? "Deny all" : "Dismiss all" };
}

/** One thing waiting in a chat: a card group (by its group) or a single card (by its id). */
export type ChatWaiting = { kind: "group" | "card"; id: string };

/** What waits in a chat, in its order: the newest waiting thing, a single card or a group, which
 * takes the light as it arrives; and the single waiting cards, unlit while a group holds it. */
export function chatWaiting(replies: readonly (readonly CardPart[])[]): {
  newest: ChatWaiting | null;
  singles: string[];
  groups: string[];
} {
  let newest: ChatWaiting | null = null;
  const singles: string[] = [];
  const groups: string[] = [];
  const waits = (part: CardPart) => part.card.status === "pending" && !part.deciding;
  for (const parts of replies) {
    const drawn = cardGroups(parts);
    for (const part of parts) {
      const group = groupOf(drawn, part);
      if (group) {
        if (group[0] !== part || !group.some(waits) || !part.card.group) continue;
        newest = { kind: "group", id: part.card.group };
        groups.push(part.card.group);
      } else if (waits(part)) {
        newest = { kind: "card", id: part.card.id };
        singles.push(part.card.id);
      }
    }
  }
  return { newest, singles, groups };
}

/** How the user has moved a chat's light: their aim and how many aims they have made, the same two
 * as the chat's newest waiting thing arrived, and the group they picked with the aim it found. */
export interface LightMoves {
  target: string | null;
  aims: number;
  arrival: { target: string | null; aims: number };
  picked: { group: string; at: string | null; aims: number } | null;
}

/** Who holds a chat's light: a group the user picked, until they aim at anything; else a waiting
 * card they aimed at since the newest thing arrived (the same card again counts); else the newest
 * waiting thing. */
export function lightOwner(
  { newest, singles, groups }: ReturnType<typeof chatWaiting>,
  { target, aims, arrival, picked }: LightMoves,
): ChatWaiting | null {
  if (picked && picked.at === target && picked.aims === aims && groups.includes(picked.group))
    return { kind: "group", id: picked.group };
  const aimedSince = target !== arrival.target || aims !== arrival.aims;
  if (target && aimedSince && singles.includes(target)) return { kind: "card", id: target };
  return newest;
}
