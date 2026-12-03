// Approval cards share their content, edits, version-bound decisions and settled receipts across
// their allowed surfaces, in the one card layout: the app they act in on the top line, the
// engine's title (a question on a card holding one action) with the summary under it, the exact
// request under Details, the user's own Ask first rule that paused it in a rule box with Edit
// rule, and its risk (else why it always asks) as the one caption under the card. An email, a Slack
// message or a text is edited in place while it waits (`in-place.tsx`), its "always"-type choices in
// the Needs approval menu left of its keys (`NeedsApprovalMenu.tsx`); an email can be sent or saved
// to Drafts with the fields and files shown. In a chat a settled card shrinks to its settled line
// (`settles`), Open in its app (or an expired card's Always allow next time) on the line and the
// card a toggle away.
import {
  createContext,
  type MouseEvent,
  type ReactNode,
  Fragment,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { type Worth, worthOf } from "../../api/worth";
import {
  CardFrame,
  CardProblem,
  type CardState,
  CardStatePill,
  type CardFrom,
} from "../../components/card-frame";
import { displayExecution } from "../../store/displayed-executions";
import { useLitCard } from "../../store/lit-card";
import { aim, press } from "../../store/voice";
import type { ApprovalCard, ApprovalDecision, DecisionBy } from "../../../contract/generated";
import type { CardEdits, CardPart } from "../../store/chat";
import { filesNow } from "./card-files";
import { faceOf } from "./card-faces";
import { useInPlace } from "./in-place";
import { useRecipientsRule } from "../../api/draft-mode";
import {
  AddingRecipients,
  hasApprovalMenu,
  NeedsApprovalMenu,
  offersRecipients,
} from "./NeedsApprovalMenu";
import { ChangeInWords, NewVersion, RevisionBar } from "./card-revision";
import {
  CardAfter,
  CardKeys,
  FailedKeys,
  SetAsideKeys,
  heldBack,
  useSendItMyself,
  WaitingInLink,
  yesKey,
} from "./card-bars";
import { useCardVoice, useWaitsOn } from "./card-voice";
import { useFailedBefore } from "./failed-before";
import { NEEDS_A_CLICK } from "../../../shared/heard-words";
import { $needsClick } from "../../store/voice";
import { AskingParts, useAsking } from "./card-asking";
import type { SpokenDecide } from "../../../shared/spoken-rule";
import { useStore } from "@nanostores/react";
import { AddPasskeyBar, ChargeShown } from "./card-charge";
import { AllowNextTime, AutoReviewKeys, PausedByRule } from "./AutoReviewCard";
import { ChangedInRevision, revisedLabels } from "./card-parts";
import { OpenIn, settledOutcome, useCardState } from "./CardActionState";
import { setAside } from "../../../shared/card-outcome";
import { bookOf, CategoryTag, type CategoryOf, pillWorth } from "./CategoryTag";
import { FigureSource } from "./FigureSource";
import {
  CardDraftContext,
  type DraftSubmission,
  SavedUnsentDraft,
  useDraftSaveProblem,
} from "../../store/card-drafts";
import { useEditingHold } from "./editing-hold";
import { LastsTheRequest } from "./MacAppCard";
import { ApprovalHead, ICON, lineSource, RequestShown, risksOf, titleOf } from "./card-view-parts";
import { Warnings } from "./card-parts";

export type Decide = (
  cardId: string,
  decision: ApprovalDecision,
  by: DecisionBy,
  edits?: CardEdits,
  expectedRevision?: number,
  decisionId?: string,
  draft?: DraftSubmission,
  /** A draft's Send carrying Allow these recipients (`allow_recipients`). */
  allowRecipients?: boolean,
  /** A spoken decide's V7 fields (`lit`, `confirm_id`; Q-R3). */
  spoken?: SpokenDecide,
) => void;

/** How a card sends the rep's decision; the view showing the transcript provides it. */
export const DecideContext = createContext<Decide>(() => undefined);

interface ApprovalCardViewProps {
  part: CardPart;
  compact?: boolean;
  /** What it's worth, when the work reaches a deal; the card's own when not given. */
  worth?: Worth;
  /** Showing it makes it "this" (a card Atlas just made in a chat). */
  aimOnShow?: boolean;
  /** Where the work that prepared it came from, outside a chat (a routine, an app item). */
  from?: CardFrom | null;
  /** One of a list the arrows walk (`use-roving-list.ts`): the card itself takes focus. */
  roving?: boolean;
  /** In a chat: once settled it shrinks to its settled line (GLOSSARY: Settled line). */
  settles?: boolean;
  /** A card group's open letter (R175): its line above is its head. */
  letter?: boolean;
}

/** A card with an editor of its own is editable as it stands: a click on a waiting card's words
 * opens its editor there, the field clicked (a line's label, `data-field`) taking the focus,
 * when the card can be edited (`can`). A click on a key, a link or a file's ✕ inside it, or one
 * that selects words, doesn't. */
function useEditAt(can: boolean, editing: boolean, edit: () => void) {
  const fields = useRef<HTMLFieldSetElement>(null);
  // The field clicked, focused once its editor is open.
  const focusOn = useRef<string | null>(null);
  useEffect(() => {
    if (!editing || focusOn.current === null) return;
    fields.current?.querySelector<HTMLElement>(`[aria-label="${focusOn.current}"]`)?.focus();
    focusOn.current = null;
  }, [editing]);
  const editAt = (event: MouseEvent<HTMLDivElement>) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;
    if (target.closest("button, a, input, textarea, select")) return;
    if (window.getSelection()?.toString()) return;
    focusOn.current = target.closest<HTMLElement>("[data-field]")?.dataset.field ?? null;
    edit();
  };
  return { fields, editAt: can ? editAt : undefined };
}

export function ApprovalCardView({
  part,
  compact = false,
  worth,
  aimOnShow = false,
  from,
  roving = false,
  settles = false,
  letter = false,
}: ApprovalCardViewProps) {
  const { deciding, problem } = part;
  const shown = useApprovalCard(part, worth, from);
  const { card, voice, waiting, stuck, inLink, inPlace, recipients, decide } = shown;
  const { editing, spoken, own } = voice;
  const outcome = settles ? settledOutcome(card) : null;
  const state = useCardState(card);
  const reminder = useFailedBefore(card);
  const asking = useAsking(card, waiting, waiting && shown.lit);
  const needsClick = useStore($needsClick) === card.id && waiting;
  useShownCard(card, waiting && aimOnShow);
  return (
    // Only the card Atlas would act on is lit: light says "this one".
    <CardFrame
      id={card.id}
      // Called by the title it prints (R120, D-b2); the engine's summary is said after it.
      label={titleOf(card)}
      // A question waiting (Q-R5): what to do now, said instead.
      description={asking ? "Say yes" : card.summary}
      lit={waiting && shown.lit}
      book={bookOf(shown.money)}
      aimable={waiting}
      compact={compact}
      roving={roving}
      settled={
        outcome && {
          ...outcome,
          icon: ICON[card.kind],
          source: lineSource(card),
          keys: (
            <SettledKeys
              card={card}
              deciding={deciding}
              problem={problem ?? own.problem}
              onAllowNextTime={() => decide("always_allow_next_time")}
            />
          ),
        }
      }
    >
      <ApprovalHead
        card={card}
        from={from}
        // A purchase's body says its own status as it changes ("Allowed in Link: paying…").
        tag={cardPill({
          card,
          state,
          money: shown.money,
          announce: !outcome && card.kind !== "finance.buy",
        })}
        // A settled line's detail already says why it failed: the card opened under it doesn't
        // say it again.
        state={outcome && state ? { ...state, reason: null } : state}
        letter={letter}
        reminder={reminder}
      />
      {waiting && (!editing || inPlace) && <ChangedInRevision changed={card.changed_in_revision} />}
      {/* Where its figure comes from, first under its Details (R131); a chat's card shows none. */}
      {card.place !== "chat" && <FigureSource of={shown.money} />}
      <CardBody
        card={card}
        face={shown.face}
        voice={voice}
        waiting={waiting}
        deciding={deciding}
        inPlace={inPlace}
        filesKept={shown.filesKept}
        onSend={shown.send}
        onSaveDraft={shown.saveDraft}
      />
      {card.paused_by_rule && <PausedByRule rule={card.paused_by_rule} waiting={waiting} />}
      {waiting && !spoken && recipients.carriesRule && recipients.rule && (
        <AddingRecipients rule={recipients.rule} />
      )}
      {waiting && card.charge && card.kind !== "finance.buy" && !card.spend && (
        // A purchase's face names its shop, amount and card already, and a cost card its credits.
        <ChargeShown charge={card.charge} />
      )}
      {waiting && voice.newer && !deciding && (
        <NewVersion onKeep={voice.keepEdits} onUse={voice.takeNewVersion} />
      )}
      <VoiceBars voice={voice} waiting={waiting} />
      {waiting && inLink && !spoken && <WaitingInLink cardId={card.id} deciding={deciding} />}
      {(waiting || stuck) && !deciding && (
        <PasskeyBar card={card} enrollment={part.addPasskey} onDecide={shown.onDecide} />
      )}
      <WhyNotYet
        card={card}
        question={asking?.question ?? null}
        refused={voice.refused || needsClick}
        midChange={voice.midChange}
        editing={voice.edited}
        inLink={inLink}
      />
      {waiting && !spoken && <Warnings warnings={risksOf(card)} />}
      {waiting && !spoken && (
        <WaitingKeys
          card={card}
          face={shown.face}
          voice={voice}
          lit={shown.lit}
          deciding={deciding}
          inPlace={inPlace}
          inLink={inLink}
          recipients={recipients}
          decide={decide}
          onYes={shown.send}
          onSaveDraft={() => shown.saveDraft(inPlace?.edits())}
        />
      )}
      <AsideOrStuckKeys card={card} deciding={deciding} decide={decide} />
      <DraftProblems card={card} />
      {stuck && card.review_problem && <CardProblem>{card.review_problem}</CardProblem>}
      <CardAfter card={card} problem={problem ?? own.problem} onLine={!!outcome} />
      {asking && <AskingParts asking={asking} />}
    </CardFrame>
  );
}

/** The pill at the right of the card's top line: its state once the user has done their part,
 * once it went or failed with its worth after a dot (off a chat); while it waits, its Grow/Save/Answer tag, except in a chat,
 * where a card carries no worth and so shows no pill. */
function cardPill({
  card,
  state,
  money,
  announce,
}: {
  card: ApprovalCard;
  state: CardState | null;
  money: CategoryOf;
  /** Said as it changes, unless the settled line above already says it. */
  announce: boolean;
}): ReactNode {
  const inChat = card.place === "chat";
  if (state)
    return (
      // Said as it changes: "Sending…", then "Sent" or "Didn't send".
      <span role={announce ? "status" : undefined} className="flex flex-none">
        <CardStatePill state={state} worth={inChat ? null : pillWorth(money)} />
      </span>
    );
  return inChat ? null : <CategoryTag {...money} />;
}

/** The card as the user sees it now (their voice's revision of it, its review problem as it
 * stands), with what it is doing and the decisions its keys send. */
function useApprovalCard(part: CardPart, given: Worth | undefined, from?: CardFrom | null) {
  const onDecide = useContext(DecideContext);
  const { card: currentCard, deciding } = part;
  // The user's unsent edits as the card's keys would send them, which a change in words carries.
  const editsNow = useRef<() => CardEdits | undefined>(() => undefined);
  const voice = useCardVoice(currentCard, onDecide, editsNow);
  const card = { ...voice.reviewedCard, review_problem: currentCard.review_problem };
  const worth = given ?? worthOf(card);
  const { editing, setEditing, spoken } = voice;
  // Set aside with Not now, it waits again only in the morning.
  const waiting = card.status === "pending" && !setAside(card);
  // While the user has edits in it, the engine holds it as theirs: no newer reply replaces it.
  useEditingHold(card.id, waiting && voice.edited);
  // Its yes failed with nothing gone: a stuck card until the user tries again or dismisses it.
  const stuck = card.status === "failed" && !!card.stuck;
  // The card a spoken "approve" acts on: it alone wears the dot light and says what to say.
  const lit = useLitCard() === card.id;
  // Link asks the user itself, so its purchase is cancelled here, never approved.
  const inLink = card.kind === "finance.buy" && card.purchase?.provider === "link";
  // Its files, and the edit of them its yes sends once the user took some off.
  const { off, kept: filesKept } = filesNow(card, voice, deciding || !!spoken);
  const money = {
    financial: card.financial,
    worth,
    estimate: worth ? null : from?.estimate,
    category: card.category,
  };
  const face = faceOf(card, off);
  // An email, a Slack message or a text is edited in place while it waits: its fields are inputs,
  // and its keys send what they say (`in-place.tsx`).
  const inPlace = waiting && !!face?.inPlace;
  const placed = useInPlace((edited) => {
    if (edited && !editing) setEditing(true);
    // Every change taken back: nothing of theirs is left to keep but the files they took off.
    if (!edited && editing) {
      if (voice.takenOff.length === 0) voice.discardDraft();
      setEditing(false);
    }
  });
  useEffect(() => {
    editsNow.current = () => ({ ...(inPlace ? placed.edits() : {}), ...filesKept });
  });
  const recipients = useRecipientsChoice(card, inPlace ? (placed.draft?.edits ?? {}) : {});
  /** A pressed decision on the card as it stands, nothing riding with it. */
  const decide = (decision: ApprovalDecision) =>
    onDecide(card.id, decision, "pressed", undefined, card.content_revision ?? 1);
  const send = () =>
    press(
      card.id,
      "approve",
      card.yes_word,
      { ...(inPlace ? placed.edits() : {}), ...filesKept },
      card,
      voice.draft(),
      recipients.carriesRule,
    );
  const saveDraft = (edits?: CardEdits) =>
    onDecide(
      card.id,
      "save_draft",
      "pressed",
      { ...edits, ...filesKept },
      card.content_revision ?? 1,
      undefined,
      voice.draft(),
    );
  return {
    onDecide,
    card,
    voice,
    waiting,
    stuck,
    lit,
    inLink,
    money,
    face,
    /** Its fields as inputs while it waits, else null. */
    inPlace: inPlace ? placed : null,
    filesKept,
    recipients,
    decide,
    send,
    saveDraft,
  };
}

/** Showing a card Atlas just made in a chat makes it "this" (`aimNow`); on screen, a card Atlas's
 * own work prepared acknowledges that work's notices. */
function useShownCard(card: ApprovalCard, aimNow: boolean) {
  useEffect(() => {
    if (aimNow) aim(card.id);
  }, [aimNow, card.id]);
  const owner = card.execution_id;
  useEffect(() => (owner ? displayExecution(owner) : undefined), [owner]);
}

/** Allow these recipients, chosen in a draft's menu, which rides with its Send: whether it is
 * chosen, the sentence it will save for the recipients typed (`edits`; the engine's, never worded
 * here), and why typed recipients can't be allowed (no one, or past the floor: the menu falls back
 * to Needs approval and says why, in the engine's words). */
function useRecipientsChoice(card: ApprovalCard, edits: CardEdits) {
  const [chosen, choose] = useState(false);
  const allowChosen = chosen && hasApprovalMenu(card) && offersRecipients(card);
  const shown = useRecipientsRule(card, edits, allowChosen);
  const rule = shown?.rule;
  const cantAllow = allowChosen && rule === null ? (shown?.why_not ?? "") : null;
  return { chosen, choose, rule, cantAllow, carriesRule: allowChosen && cantAllow === null };
}

type RecipientsChoice = ReturnType<typeof useRecipientsChoice>;
type InPlace = ReturnType<typeof useInPlace>;
type Voice = ReturnType<typeof useCardVoice>;

/** A settled card's keys on its line: Open in its app, and an expired card's Always allow next
 * time. */
function SettledKeys({
  card,
  deciding,
  problem,
  onAllowNextTime,
}: {
  card: ApprovalCard;
  deciding: boolean;
  problem?: string | null;
  onAllowNextTime: () => void;
}) {
  return (
    <>
      <OpenIn card={card} />
      <AllowNextTime card={card} deciding={deciding} problem={problem} onSave={onAllowNextTime} />
    </>
  );
}

/** What the card says: its fields as inputs while an email, a Slack message or a text waits
 * (`inPlace`), its own editor once the user opens it, else its face, a click on whose words opens
 * that editor there. */
function CardBody({
  card,
  face,
  voice,
  waiting,
  deciding,
  inPlace,
  filesKept,
  onSend,
  onSaveDraft,
}: {
  card: ApprovalCard;
  face: ReturnType<typeof faceOf>;
  voice: Voice;
  waiting: boolean;
  deciding: boolean;
  inPlace: InPlace | null;
  filesKept: CardEdits | undefined;
  onSend: () => void;
  onSaveDraft: (edits?: CardEdits) => void;
}) {
  const { editing, setEditing, spoken } = voice;
  const { fields, editAt } = useEditAt(
    waiting && !!face?.editor && !card.review_problem && !deciding && !spoken,
    editing,
    () => setEditing(true),
  );
  const stopEditing = () => {
    voice.discardDraft();
    voice.resetFiles();
    setEditing(false);
  };
  return (
    <CardDraftContext
      value={{ id: card.id, revision: card.content_revision ?? 1, draft: voice.draftOwner }}
    >
      <fieldset ref={fields} disabled={deciding || !!spoken} className="m-0 min-w-0 border-0 p-0">
        {inPlace && face?.inPlace ? (
          <Fragment key={card.content_revision ?? 1}>
            {face.inPlace({
              report: inPlace.report,
              onSend,
              marked: revisedLabels(card.changed_in_revision),
            })}
          </Fragment>
        ) : editing && waiting && face?.editor ? (
          face.editor({
            disabled: deciding || !!spoken || !!card.review_problem,
            yes: yesKey(card),
            onYes: (edits) => {
              voice.forget();
              press(
                card.id,
                "approve",
                card.yes_word,
                { ...edits, ...filesKept },
                card,
                voice.draft(),
              );
            },
            onCancel: stopEditing,
            onSaveDraft,
          })
        ) : (
          <div onClick={editAt} className={editAt ? "cursor-text" : undefined}>
            {/* A face showing nothing (a Mac app card) says it all in its head. */}
            {face ? face.shown : <RequestShown card={card} />}
          </div>
        )}
      </fieldset>
    </CardDraftContext>
  );
}

/** A waiting card's keys: an Auto Review card's own, else every card's (`CardKeys`) once the
 * user isn't editing it in its own editor and its voice has settled, a draft's Needs approval menu
 * (or a Mac app card's note that Allow lasts the request) left of them. */
function WaitingKeys({
  card,
  face,
  voice,
  lit,
  deciding,
  inPlace,
  inLink,
  recipients,
  decide,
  onYes,
  onSaveDraft,
}: {
  card: ApprovalCard;
  face: ReturnType<typeof faceOf>;
  voice: Voice;
  lit: boolean;
  deciding: boolean;
  inPlace: InPlace | null;
  inLink: boolean;
  recipients: RecipientsChoice;
  decide: (decision: ApprovalDecision) => void;
  onYes: () => void;
  onSaveDraft: () => void;
}) {
  const myself = useSendItMyself(card.id, () => decide("do_it_myself"));
  // R96: nothing can be allowed for an app Atlas is locked out of: a draft whose connection is lost
  // draws no Needs approval menu until the connection is back.
  const locked = useWaitsOn(card) !== null;
  if (card.kind === "auto_review.action" && card.auto_review)
    return (
      <AutoReviewKeys
        card={card}
        block={card.auto_review}
        lit={lit}
        deciding={deciding}
        onAlwaysAllow={() => decide("always_allow")}
      />
    );
  if ((voice.editing && !inPlace) || inLink || !voice.settled) return null;
  return (
    <CardKeys
      card={card}
      lit={lit}
      deciding={deciding}
      ready={!inPlace || (inPlace.draft?.ready ?? true)}
      canChange={(!!face?.editor || !!inPlace) && !card.review_problem}
      shortens={voice.shortens}
      menu={
        hasApprovalMenu(card) && !locked ? (
          <NeedsApprovalMenu
            card={card}
            deciding={deciding}
            allowRecipients={recipients.chosen && recipients.cantAllow === null}
            cantAllow={recipients.cantAllow}
            onAllowRecipients={recipients.choose}
          />
        ) : card.kind === "mac_app.use" ? (
          <LastsTheRequest />
        ) : undefined
      }
      onYes={onYes}
      onChangeHint={voice.changeHint}
      onSendMyself={myself.press}
      onAlwaysAllow={() => decide("always_allow")}
      onNever={() => decide("never")}
      onSaveDraft={onSaveDraft}
    />
  );
}

/** A card set aside with Not now (Bring it back now), or one whose yes failed with nothing gone:
 * a stuck card until the user tries again or dismisses it. */
function AsideOrStuckKeys({
  card,
  deciding,
  decide,
}: {
  card: ApprovalCard;
  deciding: boolean;
  decide: (decision: ApprovalDecision) => void;
}) {
  const stuck = card.status === "failed" && !!card.stuck;
  return (
    <>
      {card.status === "pending" && setAside(card) && (
        <SetAsideKeys card={card} deciding={deciding} onBringBack={() => decide("back_now")} />
      )}
      {stuck && (
        <FailedKeys
          card={card}
          deciding={deciding}
          onTryAgain={() => {
            if (!card.review_problem) decide("try_again");
          }}
          onNotNow={() => decide("not_now")}
          onDismiss={() => decide("dismiss")}
        />
      )}
    </>
  );
}

/** A spend whose passkey isn't added yet: add it, and the decision it waited for goes. */
function PasskeyBar({
  card,
  enrollment,
  onDecide,
}: {
  card: ApprovalCard;
  enrollment: CardPart["addPasskey"];
  onDecide: Decide;
}) {
  if (!enrollment) return null;
  return (
    <AddPasskeyBar
      onAdded={() =>
        onDecide(
          card.id,
          enrollment.decision,
          "pressed",
          enrollment.edits,
          card.content_revision ?? 1,
        )
      }
    />
  );
}

/** What became of the user's unsent edits: edits this computer couldn't keep, and those kept once
 * the card no longer waits. While it waits they stay in its fields, a newer version asking which
 * to keep (`NewVersion`). */
function DraftProblems({ card }: { card: ApprovalCard }) {
  const draftSaveProblem = useDraftSaveProblem(card.id);
  return (
    <>
      {draftSaveProblem && (
        <CardProblem>
          Your edits are available in this window, but could not be saved on this computer. Keep
          this window open.
        </CardProblem>
      )}
      {card.status !== "pending" && <SavedUnsentDraft id={card.id} />}
    </>
  );
}

/** What the user's voice is doing with the card: Atlas rewriting it (with Undo), and a change
 * asked in words. */
function VoiceBars({
  voice,
  waiting,
}: {
  voice: ReturnType<typeof useCardVoice>;
  waiting: boolean;
}) {
  const { revision, spoken, editing } = voice;
  return (
    <>
      {revision && waiting && !spoken && !editing && (
        <RevisionBar revision={revision} onUndo={voice.undo} />
      )}
      {voice.asking && waiting && (
        <ChangeInWords
          kind={voice.reviewedCard.kind}
          onChange={(words) => {
            voice.setAsking(false);
            voice.revise?.(words, false);
          }}
          onCancel={() => voice.setAsking(false)}
        />
      )}
    </>
  );
}

/** Why a yes doesn't go yet: a spoken one on a click-only card (or a Link purchase, which Link
 * asks for), one while the rep edits or Atlas rewrites, or a cost past the balance. */
function WhyNotYet({
  card,
  question,
  refused,
  midChange,
  editing,
  inLink,
}: {
  card: ApprovalCard;
  /** The engine's question before a first spoken yes goes (V7, Q-R5), in this line's slot. */
  question: string | null;
  refused: boolean;
  midChange: boolean;
  editing: boolean;
  inLink: boolean;
}) {
  const held = card.status === "pending" ? heldBack(card) : null;
  return (
    <>
      {question && (
        <p role="status" data-card-question="" className="m-0 text-meta font-medium text-ink">
          {question}
        </p>
      )}
      {refused && !question && (
        <p role="status" className="m-0 text-meta font-medium text-ink">
          {inLink ? "Allow it in Link: Atlas follows Link's answer." : NEEDS_A_CLICK}
        </p>
      )}
      {held && <p className="m-0 text-meta text-ink-2">{held}</p>}
      {midChange && (
        <p role="status" className="m-0 text-meta font-medium text-ink">
          {editing ? "Finish your edits first, then press its key." : "Wait for the change first."}
        </p>
      )}
    </>
  );
}
