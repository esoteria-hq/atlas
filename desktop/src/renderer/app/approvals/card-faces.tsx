// How each kind of approval card shows (its face) and how the user changes it, chosen by its kind.
import type { ReactNode } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { AutoReviewShown } from "./AutoReviewCard";
import { BrowserShown } from "./BrowserCard";
import { CalendarShown } from "./CalendarCard";
import type { FilesOff } from "./card-files";
import { AppActionShown, CostInPlace, CostShown } from "./CostCard";
import { CrmShown } from "./CrmCard";
import { EmailInPlace, EmailShown } from "./EmailCard";
import { FinanceShown, PurchaseShown } from "./FinanceCard";
import type { InPlaceProps } from "./in-place";
import { AppLaunchShown, LaunchShown } from "./LaunchCard";
import { LastsTheRequest } from "./MacAppCard";
import { NoteInPlace, NoteShown } from "./NoteCard";
import { RuleShown } from "./RuleCard";
import { OfferShown } from "./OfferCard";
import { SkillShown } from "./SkillCard";
import { SlackInPlace, SlackShown } from "./SlackCard";
import { TextInPlace, TextShown } from "./TextCard";

export type Face = {
  shown: ReactNode;
  /** Its fields as inputs while it waits, in place of `shown`. */
  inPlace?: (props: InPlaceProps) => ReactNode;
} | null;

/** Null for a request or tool-action card, which shows its exact call under Details. */
export function faceOf(card: ApprovalCard, off: FilesOff): Face {
  const { body } = card;
  const done = card.status === "sent";
  const waiting = card.status === "pending";
  switch (body.kind) {
    case "auto_review.action":
      return {
        shown: (
          <AutoReviewShown
            block={body.auto_review}
            pausedBy={card.paused_by_rule}
            waiting={waiting}
            added={
              (card.lifecycle.status === "sending" || card.lifecycle.status === "sent") &&
              card.lifecycle.always_allowed === true
            }
          />
        ),
      };
    case "mac_app.use":
      return { shown: <LastsTheRequest /> };
    case "screen_control.lease":
      return {
        shown: (
          <p className="m-0 text-meta text-ink-3">
            Stops immediately on {body.screen_control.shortcut}, mouse movement, or Stop.
          </p>
        ),
      };
    case "email.send":
      return {
        shown: <EmailShown card={card} email={body.email} off={off} />,
        inPlace: (props) => <EmailInPlace card={card} email={body.email} off={off} {...props} />,
      };
    case "calendar.change":
      return {
        shown: (
          <CalendarShown
            change={body.calendar}
            account={card.account}
            changed={waiting ? card.changed_in_revision : undefined}
          />
        ),
      };
    case "slack.send":
      return {
        shown: <SlackShown card={card} slack={body.slack} off={off} />,
        inPlace: (props) => <SlackInPlace card={card} slack={body.slack} off={off} {...props} />,
      };
    case "notes.append":
      return {
        shown: <NoteShown note={body.note} />,
        inPlace: (props) => <NoteInPlace note={body.note} {...props} />,
      };
    case "imessage.send":
      return {
        shown: <TextShown card={card} draft={body.text_message} off={off} />,
        inPlace: (props) => (
          <TextInPlace card={card} draft={body.text_message} off={off} {...props} />
        ),
      };
    case "browser.send":
      return {
        shown: <BrowserShown cardId={card.id} page={body.browser} />,
      };
    case "crm.change":
      return {
        shown: <CrmShown change={body.crm} />,
      };
    case "google.request":
    case "microsoft.request":
    case "tool.action":
    case "tool.request":
      return null;
    case "rule.change":
      return { shown: <RuleShown rule={body.rule} done={done} /> };
    case "skill.save":
      return { shown: <SkillShown skill={body.skill} done={done} /> };
    case "lessons.offer":
      return { shown: <OfferShown offer={body.offer} done={done} /> };
    case "credits.app_action":
      return { shown: <AppActionShown action={body.app_action} done={done} /> };
    case "credits.spend":
      return {
        shown: <CostShown spend={body.spend} done={done} />,
        inPlace: (props) => <CostInPlace spend={body.spend} {...props} />,
      };
    case "instantly.send":
      return {
        shown: <LaunchShown campaign={body.campaign} done={done} waiting={waiting} />,
      };
    case "app.launch":
      return {
        shown: <AppLaunchShown launch={body.app_launch} done={done} />,
      };
    case "finance.write":
      return {
        shown: (
          <FinanceShown change={body.finance} heading={card.heading || card.summary} done={done} />
        ),
      };
    case "finance.buy":
      return {
        shown: (
          <PurchaseShown
            cardId={card.id}
            purchase={body.purchase}
            paid={done}
            revision={card.content_revision}
          />
        ),
      };
    default: {
      const _exhaustive: never = body;
      return _exhaustive;
    }
  }
}
