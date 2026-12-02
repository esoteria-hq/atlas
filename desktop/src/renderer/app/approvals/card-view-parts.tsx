// The parts of an approval card's view around its body, in the one card layout (GLOSSARY: Card
// layout): its top line (the app or site it acts in, then its kind, its tag or state pill), its
// title, why it failed on one line under it, and the summary under it, a tool's write or a raw request with the exact call under Details, the source its
// settled line names, and the one caption under the card (its risk, else why it always asks).
import type { ReactNode } from "react";
import type { IconName } from "../../components/icon";
import {
  CardDetails,
  CardHead,
  CardHeading,
  type CardState,
  CardWhy,
  type CardFrom,
} from "../../components/card-frame";
import type { ApprovalCard, ApprovalKind } from "../../../contract/generated";
import { ToolActionShown } from "./card-parts";
import { kindsWhere } from "./kind-facts";

/** Each kind's icon, as the card's head and Home's line for it show it. */
export const ICON: Record<ApprovalCard["kind"], IconName> = {
  "email.send": "mail",
  "calendar.change": "cal",
  "google.request": "plug",
  "microsoft.request": "plug",
  "slack.send": "slack",
  "notes.append": "doc",
  "imessage.send": "chat",
  "crm.change": "crm",
  "browser.send": "browser",
  "credits.spend": "card",
  "instantly.send": "sales",
  "app.launch": "sales",
  "finance.write": "finance",
  "finance.buy": "finance",
  "tool.action": "plug",
  "sales.quote": "card",
  "rule.change": "shield",
  "auto_review.action": "shield",
  "mac_app.use": "computer",
  "skill.save": "book",
  "lessons.offer": "spark",
};

/** Each kind's top line after its icon: the app or site it acts in alone ("Salesforce", "Ramp",
 * "Your Mac"), never its kind after it (the user, 2026-11-06: "HubSpot", not "HubSpot · CRM
 * change"); a kind with no app of its own says the one it goes through, as Grok Bot's titlebar says
 * "Mail", "Calendar", "Slack", "Messages", else what Atlas itself does there (`named`). A tool's
 * write, a website send, a raw request and an app permission card are named by their source alone. */
const TOP_LINE: {
  [Kind in ApprovalKind]: { named: string; source?: (card: ApprovalCard) => string | undefined };
} = {
  "email.send": { named: "Email" },
  "calendar.change": { named: "Calendar" },
  "google.request": { named: "", source: (card) => card.request?.app },
  "microsoft.request": { named: "", source: (card) => card.request?.app },
  "slack.send": { named: "Slack" },
  "notes.append": { named: "Notes" },
  "imessage.send": { named: "Messages" },
  "crm.change": { named: "CRM", source: (card) => card.crm?.crm },
  "browser.send": { named: "", source: (card) => card.browser?.site },
  "credits.spend": { named: "Credits", source: (card) => card.spend?.app ?? card.app_action?.app },
  // A campaign from the user's Atlas mailboxes never names its supplier.
  "instantly.send": {
    named: "Campaign",
    source: (card) => (card.campaign && !card.campaign.atlas_mailboxes ? "Instantly" : undefined),
  },
  "app.launch": { named: "Campaign", source: (card) => card.app_launch?.app },
  "finance.write": { named: "Money app", source: (card) => card.finance?.app },
  "finance.buy": { named: "Purchase", source: (card) => card.purchase?.app },
  "tool.action": { named: "", source: (card) => card.tool_action?.app ?? card.request?.app },
  "sales.quote": { named: "Atlas" },
  "rule.change": { named: "Auto Review" },
  "auto_review.action": { named: "Auto Review", source: (card) => card.auto_review?.app },
  "mac_app.use": { named: "", source: (card) => (card.mac_app ? card.account : undefined) },
  "skill.save": { named: "Skill" },
  "lessons.offer": { named: "Atlas" },
};

/** The card's top line: the app or site it acts in, else the name its kind goes by. */
export function sourceOf(card: ApprovalCard): { source?: string; kind: string } {
  const line = TOP_LINE[card.kind];
  const source = line.source?.(card);
  return source ? { source, kind: "" } : { kind: line.named };
}

/** What kind of card it is, where it came from (its own about line, else its work's), its pill
 * (its Grow/Save/Answer tag while it waits, else its state) and when Atlas proposed it; then its
 * heading, why it failed (`state`) on one line under it, and the account it acts in when that isn't
 * the obvious one (an email's is on its From line). */
export function ApprovalHead({
  card,
  from,
  tag,
  state,
  letter = false,
  reminder = null,
}: {
  card: ApprovalCard;
  from?: CardFrom | null;
  tag: ReactNode;
  state: CardState | null;
  /** A card returned after its yes failed (FIX-SPEC-QUEUE Q3): one line under its title, plain
   * ink, no icon and no alert colour. A reminder on a ready card, not a failure. */
  reminder?: string | null;
  /** A card group's open letter (R175): its line is its head, so it draws no kind label, title
   * or chip of its own; its chip is on the line. */
  letter?: boolean;
}) {
  // Stuck too, it names its app and kind as it did while it waited: its reason says what went wrong.
  const { source, kind } = sourceOf(card);
  return (
    <header className="flex flex-col gap-0.5 empty:hidden">
      {!letter && (
        <CardHead
          icon={ICON[card.kind]}
          source={source}
          kind={kind}
          from={
            card.about || from ? { about: card.about ?? from?.about, origin: from?.origin } : null
          }
          tag={tag}
        />
      )}
      {!letter && <CardHeading>{titleOf(card)}</CardHeading>}
      {reminder && (
        <p data-failed-before="" className="m-0 text-meta font-normal text-ink-2">
          {reminder}
        </p>
      )}
      <CardWhy state={state} />
      {card.acts_from && card.kind !== "email.send" && (
        <p className="m-0 text-meta text-ink-3 [overflow-wrap:anywhere]">In {card.acts_from}</p>
      )}
    </header>
  );
}

/** The card's title: Atlas's heading, what the card is about ("Email Priya Shah"); an email's
 * subject is its own field, never the title (the user, 2026-11-06). Its summary is never said
 * again under it: the body shows what it changes. */
export const titleOf = (card: ApprovalCard) =>
  card.purchase
    ? `${card.purchase.item} · ${card.purchase.amount.display}`
    : card.heading || card.summary;

/** The settled line's source: the app or site it acted in, else its kind ("Email"). */
export function lineSource(card: ApprovalCard): string {
  const { source, kind } = sourceOf(card);
  return source || kind || card.account;
}

/** The kinds that go out under the user's name: their content is the card, so their summary is
 * never said again under the title, and they are put away with Discard, as Grok Bot's drafts are. */
export const DRAFTS = kindsWhere((facts) => facts.family === "draft");

/** A tool's write, line by line as the engine drew it from its call (before → after where it
 * changes something), or a raw Google or Microsoft request: where it acts, and the exact call
 * under Details (GLOSSARY: Details). The summary is the card's sub, under its title. */
export function RequestShown({ card }: { card: ApprovalCard }) {
  return (
    <div className="flex flex-col gap-2">
      {/* The head says the account when the user has more than one it could act in. */}
      {!card.acts_from && <p className="m-0 text-meta text-ink-3">In {card.account}</p>}
      {(card.tool_action || card.request) && (
        <CardDetails>
          {card.tool_action && <ToolActionShown action={card.tool_action} />}
          {card.request?.http_method && (
            <p className="m-0 font-mono text-faint break-all text-ink-2">
              {card.request.http_method} {card.request.url}
            </p>
          )}
          {card.request?.body && (
            <pre className="m-0 overflow-x-auto rounded-inset bg-paper p-2.5 font-mono text-faint whitespace-pre-wrap text-ink-2">
              {card.request.body}
            </pre>
          )}
        </CardDetails>
      )}
    </div>
  );
}

/** What the user should know before saying yes: its risk, one grey line above its keys, as Grok
 * Bot's risk line ("This shares your data outside this chat"); nothing when it has none. Why a card
 * always asks is never said (the user, 2026-11-06: no words repeated). */
export const risksOf = (card: ApprovalCard): string[] => (card.risk ? [card.risk] : []);
