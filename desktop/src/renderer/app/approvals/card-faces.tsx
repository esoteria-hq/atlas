// How each kind of approval card shows (its face) and how the user changes it, chosen by its kind.
import type { ReactNode } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import type { CardEdits } from "../../store/chat";
import { AutoReviewShown } from "./AutoReviewCard";
import { BrowserInPlace, BrowserShown } from "./BrowserCard";
import { CalendarInPlace, CalendarShown, changesMeeting } from "./CalendarCard";
import type { FilesOff } from "./card-files";
import { AppActionShown, CostInPlace, CostShown } from "./CostCard";
import { CrmInPlace, CrmShown } from "./CrmCard";
import { EmailInPlace, EmailShown } from "./EmailCard";
import { FinanceShown, PurchaseShown } from "./FinanceCard";
import type { InPlaceProps } from "./in-place";
import { actionTitle, AppLaunchShown, LaunchShown } from "./LaunchCard";
import { LastsTheRequest } from "./MacAppCard";
import { NoteInPlace, NoteShown } from "./NoteCard";
import { RuleShown } from "./RuleCard";
import { OfferShown } from "./OfferCard";
import { SkillShown } from "./SkillCard";
import { SlackInPlace, SlackShown } from "./SlackCard";
import { TextInPlace, TextShown } from "./TextCard";

export interface EditorProps {
  disabled: boolean;
  yes: string;
  onYes: (edits: CardEdits) => void;
  onSaveDraft: (edits: CardEdits) => void;
  onCancel: () => void;
}

export type Face = {
  shown: ReactNode;
  editor: ((props: EditorProps) => ReactNode) | null;
  /** Its fields as inputs while it waits, in place of `shown`; no editor of its own. */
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
        editor: null,
      };
    case "mac_app.use":
      return { shown: <LastsTheRequest />, editor: null };
    case "screen_control.lease":
      return {
        shown: (
          <p className="m-0 text-meta text-ink-3">
            Stops immediately on {body.screen_control.shortcut}, mouse movement, or Stop.
          </p>
        ),
        editor: null,
      };
    case "email.send":
      return {
        shown: <EmailShown card={card} email={body.email} off={off} />,
        editor: null,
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
        editor: null,
        ...(changesMeeting(body.calendar)
          ? {
              inPlace: (props: InPlaceProps) => (
                <CalendarInPlace change={body.calendar} account={card.account} {...props} />
              ),
            }
          : {}),
      };
    case "slack.send":
      return {
        shown: <SlackShown card={card} slack={body.slack} off={off} />,
        editor: null,
        inPlace: (props) => <SlackInPlace card={card} slack={body.slack} off={off} {...props} />,
      };
    case "notes.append":
      return {
        shown: <NoteShown note={body.note} />,
        editor: null,
        inPlace: (props) => <NoteInPlace note={body.note} {...props} />,
      };
    case "imessage.send":
      return {
        shown: <TextShown card={card} draft={body.text_message} off={off} />,
        editor: null,
        inPlace: (props) => (
          <TextInPlace card={card} draft={body.text_message} off={off} {...props} />
        ),
      };
    case "browser.send":
      return {
        shown: <BrowserShown cardId={card.id} page={body.browser} />,
        editor: null,
        inPlace: (props) => <BrowserInPlace cardId={card.id} page={body.browser} {...props} />,
      };
    case "crm.change":
      return {
        shown: <CrmShown change={body.crm} />,
        editor: null,
        inPlace: (props) => <CrmInPlace change={body.crm} {...props} />,
      };
    case "google.request":
    case "microsoft.request":
    case "tool.action":
    case "tool.request":
      return null;
    case "rule.change":
      return { shown: <RuleShown rule={body.rule} done={done} />, editor: null };
    case "skill.save":
      return { shown: <SkillShown skill={body.skill} done={done} />, editor: null };
    case "lessons.offer":
      return { shown: <OfferShown offer={body.offer} done={done} />, editor: null };
    case "credits.app_action":
      return {
        shown: (
          <AppActionShown
            action={body.app_action}
            done={done}
            titled={(card.heading || card.summary) === actionTitle(body.app_action)}
          />
        ),
        editor: null,
      };
    case "credits.spend":
      return {
        shown: <CostShown spend={body.spend} done={done} />,
        editor: null,
        inPlace: (props) => <CostInPlace spend={body.spend} {...props} />,
      };
    case "instantly.send":
      return {
        shown: <LaunchShown campaign={body.campaign} done={done} waiting={waiting} />,
        editor: null,
      };
    case "app.launch":
      return {
        shown: (
          <AppLaunchShown
            launch={body.app_launch}
            done={done}
            titled={(card.heading || card.summary) === actionTitle(body.app_launch)}
          />
        ),
        editor: null,
      };
    case "finance.write":
      return {
        shown: (
          <FinanceShown change={body.finance} heading={card.heading || card.summary} done={done} />
        ),
        editor: null,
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
        editor: null,
      };
    default: {
      const _exhaustive: never = body;
      return _exhaustive;
    }
  }
}
