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
import type { ApprovalCard } from "../../../contract/generated";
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

export function sourceOf(card: ApprovalCard): { source?: string; kind: string } {
  const { body } = card;
  switch (body.kind) {
    case "email.send":
      return { kind: "Email" };
    case "calendar.change":
      return { kind: "Calendar" };
    case "google.request":
    case "microsoft.request":
    case "tool.request":
      return body.request.app ? { source: body.request.app, kind: "" } : { kind: "" };
    case "slack.send":
      return { kind: "Slack" };
    case "notes.append":
      return { kind: "Notes" };
    case "imessage.send":
      return { kind: "Messages" };
    case "crm.change":
      return body.crm.crm ? { source: body.crm.crm, kind: "" } : { kind: "CRM" };
    case "browser.send":
      return body.browser.site ? { source: body.browser.site, kind: "" } : { kind: "" };
    case "credits.spend":
      return body.spend.app ? { source: body.spend.app, kind: "" } : { kind: "Credits" };
    case "credits.app_action":
      return body.app_action.app ? { source: body.app_action.app, kind: "" } : { kind: "Credits" };
    case "instantly.send":
      return !body.campaign.atlas_mailboxes
        ? { source: "Instantly", kind: "" }
        : { kind: "Campaign" };
    case "app.launch":
      return body.app_launch.app ? { source: body.app_launch.app, kind: "" } : { kind: "Campaign" };
    case "finance.write":
      return body.finance.app ? { source: body.finance.app, kind: "" } : { kind: "Money app" };
    case "finance.buy":
      return body.purchase.app ? { source: body.purchase.app, kind: "" } : { kind: "Purchase" };
    case "tool.action":
      return body.tool_action.app ? { source: body.tool_action.app, kind: "" } : { kind: "" };
    case "sales.quote":
      return { kind: "Atlas" };
    case "rule.change":
      return { kind: "Auto Review" };
    case "auto_review.action":
      return body.auto_review.app
        ? { source: body.auto_review.app, kind: "" }
        : { kind: "Auto Review" };
    case "mac_app.use":
      return card.account ? { source: card.account, kind: "" } : { kind: "" };
    case "screen_control.lease":
      return body.screen_control.device_name
        ? { source: body.screen_control.device_name, kind: "Full-screen control" }
        : { kind: "Full-screen control" };
    case "skill.save":
      return { kind: "Skill" };
    case "lessons.offer":
      return { kind: "Atlas" };
    default: {
      const _exhaustive: never = body;
      return _exhaustive;
    }
  }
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
  from?: CardFrom | null | undefined;
  tag: ReactNode;
  state: CardState | null;
  reminder?: string | null | undefined;
  letter?: boolean | undefined;
}) {
  const { source, kind } = sourceOf(card);
  return (
    <header className="flex flex-col gap-0.5 empty:hidden">
      {!letter && (
        <CardHead
          icon={ICON[card.kind]}
          {...(source !== undefined ? { source } : {})}
          kind={kind}
          from={
            card.about || from
              ? {
                  about: card.about ?? from?.about ?? null,
                  ...(from?.origin !== undefined ? { origin: from.origin } : {}),
                }
              : null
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
  card.body.kind === "finance.buy"
    ? `${card.body.purchase.item} · ${card.body.purchase.amount.display}`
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
  const { body } = card;
  const action = body.kind === "tool.action" ? body.tool_action : null;
  const request =
    body.kind === "google.request" ||
    body.kind === "microsoft.request" ||
    body.kind === "tool.request"
      ? body.request
      : null;
  return (
    <div className="flex flex-col gap-2">
      {!card.acts_from && <p className="m-0 text-meta text-ink-3">In {card.account}</p>}
      {(action || request) && (
        <CardFolded>
          {action && <ToolActionShown action={action} />}
          {request?.http_method && (
            <p className="m-0 font-mono text-faint break-all text-ink-2">
              {request.http_method} {request.url}
            </p>
          )}
          {request?.body && (
            <pre className="m-0 overflow-x-auto rounded-inset bg-paper p-2.5 font-mono text-faint whitespace-pre-wrap text-ink-2">
              {request.body}
            </pre>
          )}
        </CardFolded>
      )}
    </div>
  );
}

export const risksOf = (card: ApprovalCard): string[] => (card.risk ? [card.risk] : []);
