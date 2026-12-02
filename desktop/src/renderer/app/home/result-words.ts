// A Result's words on Home (GLOSSARY: Result; .scratch/home-today-output/issues/02): what kind of
// thing it was and the app it acted in ("Email · Gmail"), what happened there ("Sent"), what let
// it go (without asking, or because the user asked for it), whether the user can ask to be asked
// first next time, and the Ask first rule that key saves, naming the action and whom it reached.
import type { TrailRecord } from "../../api/trail";
import { wentThrough } from "../../../shared/yes-word";
import { letGoBy } from "../trail";

/** What a kind of work is, by the record's `origin`: what it is ("Email"), its app when its link
 * doesn't name one, the yes word whose past form says what happened when it went ("Send": Sent,
 * as a card's pill says it), and how an Ask first rule names doing it to someone ("emailing"). */
interface WorkKind {
  origin: RegExp;
  kind: string;
  app?: string;
  yes: string;
  doing?: string;
}

const WORK: readonly WorkKind[] = [
  { origin: /^(email_draft|email_mutation)/, kind: "Email", yes: "Send", doing: "emailing" },
  {
    origin: /^instantly/,
    kind: "Email",
    app: "Instantly",
    yes: "Send",
    doing: "emailing",
  },
  { origin: /^calendar/, kind: "Invite", app: "Calendar", yes: "Book", doing: "inviting" },
  { origin: /^slack/, kind: "Message", app: "Slack", yes: "Send", doing: "messaging" },
  { origin: /^teams/, kind: "Message", app: "Teams", yes: "Post", doing: "messaging" },
  { origin: /^imessage/, kind: "Text", app: "Messages", yes: "Send", doing: "texting" },
  { origin: /^crm/, kind: "CRM update", yes: "Update" },
  { origin: /^cloud_computer/, kind: "Task", app: "Cloud computer", yes: "Do" },
  { origin: /^routine_saved/, kind: "Routine", app: "Atlas", yes: "Save" },
  { origin: /^skill_saved/, kind: "Skill", app: "Atlas", yes: "Save" },
];

const kindOf = (record: TrailRecord) =>
  WORK.find((kind) => kind.origin.test(record.from ?? "")) ?? null;

/** Its top line before its state: its kind, then the app it acted in as its link names it, else
 * by the kind of work ("Email · Gmail", "Message · Slack", "Email" with no app known). */
export const resultTopLine = (record: TrailRecord): string => {
  const kind = kindOf(record);
  return [kind?.kind, record.opens?.app ?? kind?.app].filter(Boolean).join(" · ");
};

/** What happened: the yes its card said gone through where the engine's Trail names it
 * ("Accepted"), else its kind's (Sent, Booked, Updated…); Sent for anything else that reached
 * someone. */
export const resultOutcome = (record: TrailRecord): string =>
  wentThrough(record.yes ?? kindOf(record)?.yes ?? (record.out ? "Send" : "Do"));

/** What let it go, as its box says it: a box labelled "Went without asking" with what did ("your
 * rule “…”", "Auto Review", "Always allow on vivek@esoteria.ai"), or, for what the user asked for,
 * "You asked for this" alone; null with no say-so. */
export function letGoOf(by: TrailRecord["by"]): { label: string; words?: string } | null {
  if (!by) return null;
  const went = (words: string) => ({ label: "Went without asking", words });
  switch (by.kind) {
    case "asked":
      return { label: "You asked for this" };
    case "rule":
    case "always_allow":
    case "auto_review":
    case "allowed_once":
    case "routine":
      return went(letGoBy(by.kind, by.name));
    case "own":
    case "round":
    case "tidy_up":
      return went("Atlas's own work");
    case "yes":
    case "spoken":
    case "typed":
      return went("your yes");
  }
}

/** Whether "Ask me first next time" is offered: only for what a check let go (a rule, Always
 * allow, Auto Review), which an Ask first rule would stop. */
export const offersAskFirst = (by: TrailRecord["by"]): boolean =>
  by?.kind === "rule" || by?.kind === "always_allow" || by?.kind === "auto_review";

/** The Ask first rule "Ask me first next time" saves: the action and whom it reached ("Ask me
 * before emailing Priya Shah <priya@acme.com>."), else the action as the record says it. */
export function askFirstRuleOf(record: TrailRecord): string {
  const to = record.sent?.to?.join(" or ");
  const doing = kindOf(record)?.doing;
  if (to && doing) return `Ask me before ${doing} ${to}.`;
  if (to) return `Ask me before sending anything to ${to}.`;
  return `Ask me before doing this again: ${record.text}`;
}
