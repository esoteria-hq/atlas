// The parts of an approval card's view around its body, in the one card layout:
// its top line (the app or site it acts in, then its kind, its tag or state pill), its
// title, why it failed on one line under it, and the summary under it, a tool's write or a raw request with the exact call under Details, the source its
// settled line names, and the one caption under the card (its risk, else why it always asks).
import type { ReactNode } from "react";
import type { IconName } from "../../components/icon";
import {
  CardFolded,
  CardHead,
  CardHeading,
  type CardState,
  CardWhy,
  type CardFrom,
} from "../../components/card-frame";
import type { ApprovalCard, ApprovalKind } from "../../../contract/generated";
import { ToolActionShown } from "./card-parts";
import { kindsWhere } from "../../../shared/card-kind-facts";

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
  "screen_control.lease": "computer",
  "skill.save": "book",
  "lessons.offer": "spark",
};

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
  "screen_control.lease": {
    named: "Full-screen control",
    source: (card) => card.screen_control?.device_name,
  },
  "skill.save": { named: "Skill" },
  "lessons.offer": { named: "Atlas" },
};

export function sourceOf(card: ApprovalCard): { source?: string; kind: string } {
  const line = TOP_LINE[card.kind];
  const source = line.source?.(card);
  return source ? { source, kind: "" } : { kind: line.named };
}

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
  reminder?: string | null;
  letter?: boolean;
}) {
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
      {!letter && card.acts_from && card.kind !== "email.send" && card.kind !== "slack.send" && (
        <p className="m-0 text-meta text-ink-3 [overflow-wrap:anywhere]">In {card.acts_from}</p>
      )}
    </header>
  );
}

export const titleOf = (card: ApprovalCard) =>
  card.purchase
    ? `${card.purchase.item} · ${card.purchase.amount.display}`
    : card.heading || card.summary;

export function lineSource(card: ApprovalCard): string {
  const { source, kind } = sourceOf(card);
  return source || kind || card.account;
}

export const DRAFTS = kindsWhere((facts) => facts.family === "draft");

/** A tool's write, line by line as the engine drew it from its call (before → after where it
 * changes something), or a raw Google or Microsoft request: where it acts, and the exact call
 * under Details. The summary is the card's sub, under its title. */
export function RequestShown({ card }: { card: ApprovalCard }) {
  return (
    <div className="flex flex-col gap-2">
      {!card.acts_from && <p className="m-0 text-meta text-ink-3">In {card.account}</p>}
      {(card.tool_action || card.request) && (
        <CardFolded>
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
        </CardFolded>
      )}
    </div>
  );
}

export const risksOf = (card: ApprovalCard): string[] => (card.risk ? [card.risk] : []);
