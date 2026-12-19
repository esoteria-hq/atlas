// A Result's words on Home: what kind of
// thing it was and the app it acted in ("Email · Gmail"), what happened there ("Sent"), what let
// it go (without asking, or because the user asked for it), whether the user can ask to be asked
// first next time, and the Ask first rule that key saves, naming the action and whom it reached.
import type { TrailAttribution, TrailEntry } from "../../api/trail";
import { wentThrough } from "../../../shared/yes-word";
import { byWords, letGoBy } from "../trail";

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

const kindOf = (record: TrailEntry) =>
  WORK.find((kind) => kind.origin.test(record.display?.from ?? "")) ?? null;

export const resultTopLine = (record: TrailEntry): string => {
  const kind = kindOf(record);
  return [kind?.kind, record.receipt?.opens?.app ?? kind?.app].filter(Boolean).join(" · ");
};

export const resultOutcome = (record: TrailEntry): string =>
  wentThrough(
    record.attribution?.yes ?? kindOf(record)?.yes ?? (record.flags?.out ? "Send" : "Do"),
  );

export function homeByWords(by: TrailAttribution["by"]): string | null {
  if (by?.kind === "auto_review") return null;
  return byWords(by);
}

export function letGoOf(by: TrailAttribution["by"]): { label: string; words?: string } | null {
  if (!by) return null;
  const went = (words: string) => ({ label: "Went without asking", words });
  switch (by.kind) {
    case "asked":
      return { label: "You asked for this" };
    case "auto_review":
      return { label: "Went without asking" };
    case "rule":
    case "always_allow":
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

export const offersAskFirst = (by: TrailAttribution["by"]): boolean =>
  by?.kind === "rule" || by?.kind === "always_allow" || by?.kind === "auto_review";

export function askFirstRuleOf(record: TrailEntry): string {
  const to = record.receipt?.sent?.to?.join(" or ");
  const doing = kindOf(record)?.doing;
  if (to && doing) return `Ask me before ${doing} ${to}.`;
  if (to) return `Ask me before sending anything to ${to}.`;
  return `Ask me before doing this again: ${record.text}`;
}
