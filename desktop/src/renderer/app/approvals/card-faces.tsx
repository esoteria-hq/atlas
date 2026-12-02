// How each kind of approval card shows (its face), chosen by its kind: what it shows as it stands,
// and how the user changes it, either in place while it waits (an email, a Slack message, a text:
// `in-place.tsx`) or in an editor of its own with Cancel and its yes (a meeting, a note, a CRM
// change, a website's fields, a cost card's count). A card that is approved or dismissed as it
// stands has neither.
import type { ReactNode } from "react";
import type { ApprovalCard, ApprovalKind } from "../../../contract/generated";
import type { CardEdits } from "../../store/chat";
import { AutoReviewShown } from "./AutoReviewCard";
import { BrowserEditor, BrowserShown } from "./BrowserCard";
import { CalendarEditor, CalendarShown } from "./CalendarCard";
import type { FilesOff } from "./card-files";
import { AppActionShown, CostEditor, CostShown } from "./CostCard";
import { CrmEditor, CrmShown } from "./CrmCard";
import { EmailInPlace, EmailShown } from "./EmailCard";
import { FinanceShown, PurchaseShown } from "./FinanceCard";
import type { InPlaceProps } from "./in-place";
import { AppLaunchShown, LaunchShown } from "./LaunchCard";
import { NoteEditor, NoteShown } from "./NoteCard";
import { QuoteShown } from "./QuoteCard";
import { RuleShown } from "./RuleCard";
import { OfferShown } from "./OfferCard";
import { SkillShown } from "./SkillCard";
import { SlackInPlace, SlackShown } from "./SlackCard";
import { TextInPlace, TextShown } from "./TextCard";

export interface EditorProps {
  disabled: boolean;
  /** The words on the card's yes key (`yesKey`), on the editor's own yes. */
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

/** The kinds that spend credits or Atlas balance, launch, change a money app, buy, or are
 * Atlas's own suggestion to save (`paidFace`). */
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

/** How a card shows by its kind, and its editor (null for a launch card, a Finance card and a cost
 * card that runs an app's action, which can't be edited); null for a request card, which shows its
 * summary and the exact request and can't be edited, and for a card missing its kind's body. An
 * email's, a Slack message's or a text's files show as `off` says, in place too. */
export function faceOf(card: ApprovalCard, off: FilesOff): Face {
  switch (card.kind) {
    // Allowed or denied as it stands: Atlas asks again for a different action.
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
    // Asking to use an app on the user's Mac: its title and the line under it say it all.
    case "mac_app.use":
      return card.mac_app ? { shown: null, editor: null } : null;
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
      // A cancel or an answer to an invite is applied as it stands: the user asks Atlas to change
      // it.
      const fixed = calendar.action === "cancel" || calendar.action === "respond";
      return {
        shown: (
          <CalendarShown
            change={calendar}
            account={card.account}
            changed={card.status === "pending" ? card.changed_in_revision : undefined}
          />
        ),
        editor: fixed ? null : (props) => <CalendarEditor change={calendar} {...props} />,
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
        editor: (props) => <NoteEditor note={note} {...props} />,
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
        editor: (props) => <BrowserEditor page={page} {...props} />,
      };
    }
    case "crm.change": {
      const change = card.crm;
      if (!change) return null;
      return {
        shown: <CrmShown change={change} />,
        editor: (props) => <CrmEditor change={change} {...props} />,
      };
    }
    // A request card, a raw one or a tool's write, shows its summary and the exact call
    // (`RequestShown`).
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

/** How a card that spends credits or Atlas balance, launches, changes a money app, buys or changes
 * an Auto Review rule shows, and its editor (a cost card's count alone). */
function paidFace(card: ApprovalCard, kind: PaidKind): Face {
  const done = card.status === "sent";
  const waiting = card.status === "pending";
  switch (kind) {
    // An "Add rule?" card is saved or dismissed as it stands: a new sentence is asked in words.
    case "rule.change":
      return card.rule ? { shown: <RuleShown rule={card.rule} done={done} />, editor: null } : null;
    // A "Save as a skill?" card is saved or dismissed as it stands, as an "Add rule?" card is.
    case "skill.save":
      return card.skill
        ? { shown: <SkillShown skill={card.skill} done={done} />, editor: null }
        : null;
    // A Lessons offer is taken or dismissed as it stands.
    case "lessons.offer":
      return card.offer
        ? { shown: <OfferShown offer={card.offer} done={done} />, editor: null }
        : null;
    // A Sales quote is paid or dismissed as it stands: Change asks Atlas in words.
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
      // A cost card that runs an app's action is approved or dismissed as it stands.
      if (card.app_action) {
        return { shown: <AppActionShown action={card.app_action} done={done} />, editor: null };
      }
      const { spend } = card;
      if (!spend) return null;
      return {
        shown: <CostShown spend={spend} done={done} />,
        editor: (props) => <CostEditor spend={spend} {...props} />,
      };
    }
    // A launch card is approved or dismissed as it stands.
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
    // A Finance card too: the user asks Atlas for a new one to change it.
    case "finance.write":
      if (!card.finance) return null;
      return {
        shown: (
          <FinanceShown change={card.finance} heading={card.heading || card.summary} done={done} />
        ),
        editor: null,
      };
    // A purchase is allowed or denied in Link, never edited here.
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
