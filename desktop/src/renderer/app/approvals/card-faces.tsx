// How each kind of approval card shows (its face) and how the user changes it, chosen by its kind.
import type { ReactNode } from "react";
import type { ApprovalCard, ApprovalKind } from "../../../contract/generated";
import type { CardEdits } from "../../store/chat";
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
import { QuoteShown } from "./QuoteCard";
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

type PaidKind = Extract<
  ApprovalKind,
  | "rule.change"
  | "skill.save"
  | "lessons.offer"
  | "sales.quote"
  | "credits.spend"
  | "instantly.send"
  | "app.launch"
  | "finance.write"
  | "finance.buy"
>;

/** Null for a request card, which shows its exact request, and a card missing its kind's body. */
export function faceOf(card: ApprovalCard, off: FilesOff): Face {
  switch (card.kind) {
    case "auto_review.action": {
      const block = card.auto_review;
      if (!block) return null;
      return {
        shown: (
          <AutoReviewShown
            block={block}
            pausedBy={card.paused_by_rule}
            waiting={card.status === "pending"}
            added={card.always_allowed === true}
          />
        ),
        editor: null,
      };
    }
    case "mac_app.use":
      return card.mac_app ? { shown: <LastsTheRequest />, editor: null } : null;
    case "screen_control.lease":
      return card.screen_control
        ? {
            shown: (
              <p className="m-0 text-meta text-ink-3">
                Stops immediately on {card.screen_control.shortcut}, mouse movement, or Stop.
              </p>
            ),
            editor: null,
          }
        : null;
    case "email.send": {
      const { email } = card;
      if (!email) return null;
      return {
        shown: <EmailShown card={card} email={email} off={off} />,
        editor: null,
        inPlace: (props) => <EmailInPlace card={card} email={email} off={off} {...props} />,
      };
    }
    case "calendar.change": {
      const { calendar } = card;
      if (!calendar) return null;
      return {
        shown: (
          <CalendarShown
            change={calendar}
            account={card.account}
            changed={card.status === "pending" ? card.changed_in_revision : undefined}
          />
        ),
        editor: null,
      };
    }
    case "slack.send": {
      const { slack } = card;
      if (!slack) return null;
      return {
        shown: <SlackShown card={card} slack={slack} off={off} />,
        editor: null,
        inPlace: (props) => <SlackInPlace card={card} slack={slack} off={off} {...props} />,
      };
    }
    case "notes.append": {
      const { note } = card;
      if (!note) return null;
      return {
        shown: <NoteShown note={note} />,
        editor: null,
        inPlace: (props) => <NoteInPlace note={note} {...props} />,
      };
    }
    case "imessage.send": {
      const draft = card.text_message;
      if (!draft) return null;
      return {
        shown: <TextShown card={card} draft={draft} off={off} />,
        editor: null,
        inPlace: (props) => <TextInPlace card={card} draft={draft} off={off} {...props} />,
      };
    }
    case "browser.send": {
      const page = card.browser;
      if (!page) return null;
      return {
        shown: <BrowserShown cardId={card.id} page={page} />,
        editor: null,
      };
    }
    case "crm.change": {
      const change = card.crm;
      if (!change) return null;
      return {
        shown: <CrmShown change={change} />,
        editor: null,
      };
    }
    case "google.request":
    case "microsoft.request":
    case "tool.action":
      return null;
    case "rule.change":
    case "skill.save":
    case "lessons.offer":
    case "sales.quote":
    case "credits.spend":
    case "instantly.send":
    case "app.launch":
    case "finance.write":
    case "finance.buy":
      return paidFace(card, card.kind);
    default: {
      const _exhaustive: never = card.kind;
      return _exhaustive;
    }
  }
}

function paidFace(card: ApprovalCard, kind: PaidKind): Face {
  const done = card.status === "sent";
  const waiting = card.status === "pending";
  switch (kind) {
    case "rule.change":
      return card.rule ? { shown: <RuleShown rule={card.rule} done={done} />, editor: null } : null;
    case "skill.save":
      return card.skill
        ? { shown: <SkillShown skill={card.skill} done={done} />, editor: null }
        : null;
    case "lessons.offer":
      return card.offer
        ? { shown: <OfferShown offer={card.offer} done={done} />, editor: null }
        : null;
    case "sales.quote":
      if (!card.quote) return null;
      return {
        shown: (
          <QuoteShown
            quote={card.quote}
            cardId={card.id}
            waiting={waiting}
            contentRevision={card.content_revision ?? 1}
          />
        ),
        editor: null,
      };
    case "credits.spend": {
      if (card.app_action) {
        return { shown: <AppActionShown action={card.app_action} done={done} />, editor: null };
      }
      const { spend } = card;
      if (!spend) return null;
      return {
        shown: <CostShown spend={spend} done={done} />,
        editor: null,
        inPlace: (props) => <CostInPlace spend={spend} {...props} />,
      };
    }
    case "instantly.send":
      if (!card.campaign) return null;
      return {
        shown: <LaunchShown campaign={card.campaign} done={done} waiting={waiting} />,
        editor: null,
      };
    case "app.launch":
      if (!card.app_launch) return null;
      return {
        shown: <AppLaunchShown launch={card.app_launch} done={done} />,
        editor: null,
      };
    case "finance.write":
      if (!card.finance) return null;
      return {
        shown: (
          <FinanceShown change={card.finance} heading={card.heading || card.summary} done={done} />
        ),
        editor: null,
      };
    case "finance.buy":
      if (!card.purchase) return null;
      return {
        shown: <PurchaseShown cardId={card.id} purchase={card.purchase} paid={done} />,
        editor: null,
      };
    default: {
      const _exhaustive: never = kind;
      return _exhaustive;
    }
  }
}
