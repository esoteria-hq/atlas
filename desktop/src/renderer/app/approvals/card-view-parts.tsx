// The parts of an approval card's view around its body, in the one card layout: its top line (the
// app or site it acts in, then its kind, its tag or state pill), its title, why it failed on one
// line under it, and the summary under it, a tool's write or a raw request with the exact call
// under Details, the source its settled line names, and the one caption under the card (its risk,
// else why it always asks).
import type { ReactNode } from "react";
import {
  CardFolded,
  CardHead,
  CardHeading,
  type CardState,
  CardWhy,
  type CardFrom,
} from "../../components/card-frame";
import type { ApprovalCard } from "../../../contract/generated";
import type { CardEdits } from "../../store/chat";
import { AppLogo, logoIdOf } from "./app-logo";
import { ICON } from "./card-icons";
import { changesMeeting } from "./CalendarCard";
import { actionTitle, actionWords } from "./LaunchCard";
import { Lines, ToolActionShown } from "./card-parts";
import { requestFacts } from "./request-facts";
import { kindsWhere } from "../../../shared/card-kind-facts";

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
      return { source: "Instantly", kind: "" };
    case "app.launch":
      return body.app_launch.app ? { source: body.app_launch.app, kind: "" } : { kind: "Campaign" };
    case "finance.write":
      return body.finance.app ? { source: body.finance.app, kind: "" } : { kind: "Money app" };
    case "finance.buy":
      return body.purchase.app ? { source: body.purchase.app, kind: "" } : { kind: "Purchase" };
    case "tool.action":
      return body.tool_action.app ? { source: body.tool_action.app, kind: "" } : { kind: "" };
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

const NO_EDITS: CardEdits = {};

export function ApprovalHead({
  card,
  from,
  tag,
  state,
  letter = false,
  reminder = null,
  edits = NO_EDITS,
}: {
  card: ApprovalCard;
  /** What the user has changed on it so far. */
  edits?: CardEdits | undefined;
  from?: CardFrom | null | undefined;
  tag: ReactNode;
  state: CardState | null;
  reminder?: string | null | undefined;
  letter?: boolean | undefined;
}) {
  const { source, kind } = sourceOf(card);
  const logo = logoIdOf(card);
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
          mark={logo ? <AppLogo id={logo} className="size-5" /> : undefined}
          plain={!source || !!logo || titleOf(card).includes(source)}
          title={<DrawnTitle card={card} edits={edits} />}
        />
      )}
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

/** The card's title as it is drawn: the engine's, without what the card says under it, and never
 * naming what the user has since changed. `said` is the whole of it, for a screen reader. */
function drawnTitle(card: ApprovalCard, edits: CardEdits): { drawn: string; said: string } {
  const said = titleOf(card);
  const { body } = card;
  if (body.kind === "email.send") {
    // Atlas's own heading says why; the line made from its fields says its subject a second time.
    const subject = body.email.subject.replace(/^(?:re|fwd?):\s*/i, "");
    const drawn = said.endsWith(`: ${subject}`) ? said.slice(0, -subject.length - 2) : said;
    const [first] = body.email.to;
    if ("to" in edits && edits.to && first && drawn.includes(first)) {
      const now = `Email to ${edits.to.join(", ")}`;
      return { drawn: now, said: now };
    }
    return { drawn, said: "subject" in edits ? drawn : said };
  }
  if (body.kind === "crm.change") {
    const drawn = `Change ${body.crm.name} in ${body.crm.crm}`;
    if (!said.startsWith(`${drawn}:`)) return { drawn: said, said };
    return { drawn, said: Object.keys(edits).length ? drawn : said };
  }
  if (body.kind === "calendar.change" && changesMeeting(body.calendar)) {
    const { title } = body.calendar;
    const drawn = title ? said.replace(`: ${title}`, "") : said;
    if ("attendees" in edits && edits.attendees && body.calendar.attendees[0]) {
      const now = edits.attendees.length
        ? `Invite ${edits.attendees.join(", ")}`
        : "Put it on your calendar";
      if (drawn.includes(body.calendar.attendees[0])) return { drawn: now, said: now };
    }
    return { drawn, said: "title" in edits ? drawn : said };
  }
  if (body.kind === "credits.app_action" || body.kind === "app.launch") {
    // "Run Email-Finder in Hunter" names the action as its program does.
    const { action, app } = body.kind === "app.launch" ? body.app_launch : body.app_action;
    if (said === actionTitle({ action, app }))
      return { drawn: `${actionWords(action)} in ${app}`, said };
  }
  return { drawn: said, said };
}

function DrawnTitle({ card, edits }: { card: ApprovalCard; edits: CardEdits }) {
  const { drawn, said } = drawnTitle(card, edits);
  if (card.body.kind === "finance.buy")
    return (
      <CardHeading said={titleOf(card)}>
        <PriceTitle card={card} />
      </CardHeading>
    );
  return <CardHeading said={said === drawn ? undefined : said}>{drawn}</CardHeading>;
}

/** What a yes would pay, the largest thing on its card. */
function PriceTitle({ card }: { card: ApprovalCard }) {
  if (card.body.kind !== "finance.buy") return null;
  const { item, amount } = card.body.purchase;
  return (
    <>
      {item}
      <span className="sr-only"> · </span>
      <span className="block font-display text-page-narrow leading-[1.25] font-bold text-ink">
        {amount.display}
      </span>
    </>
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
 * changes something), or a raw Google or Microsoft request: where it acts and what it holds, with
 * the exact call under Details. The summary is the card's sub, under its title. */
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
      {action && <ToolActionShown action={action} title={titleOf(card)} />}
      {request && <Lines lines={requestFacts(request, titleOf(card))} />}
      {request && (
        <CardFolded>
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
