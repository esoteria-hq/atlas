// An approval card's view in the one card layout: its head, body, keys and settled receipt.
import {
  type MouseEvent,
  type ReactNode,
  Fragment,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { type CardWorth, worthOf } from "../../api/worth";
import {
  CardFoldEnd,
  CardFrame,
  CardProblem,
  type CardState,
  CardStatePill,
  type CardFrom,
} from "../../components/card-frame";
import { SpokenBar } from "../../components/proposal-card";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { NavigatorContext } from "../../store/nav";
import { canvasPieceOf, openPiece } from "../make";
import { displayExecution } from "../../store/displayed-executions";
import { useApprovals } from "../../store/approvals";
import { useLitCard } from "../../store/lit-card";
import { aim, type Heard, press, undoFor } from "../../store/voice";
import type { ApprovalCard, ApprovalDecision } from "../../../contract/generated";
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
import { ChangeInWords, KeptYours, RevisionBar } from "./card-revision";
import {
  CardAfter,
  CardKeys,
  FailedKeys,
  SetAsideKeys,
  heldBack,
  useSendItMyself,
  WaitingInLink,
} from "./card-bars";
import { yesKey } from "../../../shared/yes-key";
import { useCardVoice, useWaitsOn } from "./card-voice";
import { useFailedBefore } from "./failed-before";
import { NEEDS_A_CLICK } from "../../../shared/heard-words";
import { $needsClick } from "../../store/voice";
import { AskingParts, useAsking } from "./card-asking";
import { useStore } from "@nanostores/react";
import { AddPasskeyBar, ChargeShown } from "./card-charge";
import { AllowNextTime, AutoReviewKeys, PausedByRule, PausedBySetting } from "./AutoReviewCard";
import { ChangedInRevision, revisedLabels } from "./card-parts";
import { OpenIn, settledOutcome, useCardState } from "./CardActionState";
import { setAside } from "../../../shared/card-outcome";
import { bookOf, CategoryTag, type CategoryOf, pillWorth } from "./CategoryTag";
import { FigureGoal, FigureSource } from "./FigureSource";
import {
  CardDraftContext,
  EarlierUnsentDraft,
  SavedUnsentDraft,
  useDraftSaveProblem,
} from "../../store/card-drafts";
import { type Decide, DecideContext } from "./decide-context";
import { useEditingHold } from "./editing-hold";
import { AppLogo, logoIdOf } from "./app-logo";
import { ICON } from "./card-icons";
import { ApprovalHead, lineSource, RequestShown, risksOf, titleOf } from "./card-view-parts";
import { Warnings } from "./card-parts";

interface ApprovalCardViewProps {
  part: CardPart;
  compact?: boolean | undefined;
  worth?: CardWorth | undefined;
  aimOnShow?: boolean | undefined;
  from?: CardFrom | null | undefined;
  roving?: boolean | undefined;
  /** In a chat: once settled it shrinks to its settled line. */
  settles?: boolean | undefined;
  letter?: boolean | undefined;
}

function useEditAt(can: boolean, editing: boolean, edit: () => void) {
  const fields = useRef<HTMLFieldSetElement>(null);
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
  const navigator = useContext(NavigatorContext);
  const canvasLink = canvasPieceOf(from?.files);
  const shown = useApprovalCard(part, worth, from);
  const { card, voice, waiting, stuck, inLink, inPlace, recipients, decide } = shown;
  const { editing, spoken, own } = voice;
  const counting = !!spoken && undoFor(spoken) > 0;
  // Its keys are drawn, so the countdown stands in their room; else it has a line of its own.
  const hasFoot =
    card.body.kind !== "auto_review.action" && !inLink && voice.settled && (!editing || !!inPlace);
  const countsInFoot = counting && hasFoot;
  const logo = logoIdOf(card);
  const outcome = settles ? settledOutcome(card) : null;
  const state = useCardState(card);
  const reminder = useFailedBefore(card);
  // The engine takes a typed yes only while one card waits in the chat.
  const alone =
    useStore(useApprovals().$approvals).parts.filter(
      (each) => each.card.session_id === card.session_id && each.card.status === "pending",
    ).length <= 1;
  const asking = useAsking(card, waiting, waiting && shown.lit);
  const needsClick = useStore($needsClick) === card.id && waiting;
  useShownCard(card, waiting && aimOnShow);
  return (
    <CardFrame
      id={card.id}
      label={titleOf(card)}
      description={asking ? "Say yes" : card.summary}
      lit={waiting && shown.lit}
      book={bookOf(shown.money)}
      aimable={waiting}
      compact={compact}
      nested={letter}
      roving={roving}
      settled={
        outcome && {
          ...outcome,
          icon: ICON[card.kind],
          mark: logo ? <AppLogo id={logo} className="size-4" /> : undefined,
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
        // Settled in a chat, its line has said how it ended.
        tag={
          outcome
            ? null
            : cardPill({ card, state, money: shown.money, announce: card.kind !== "finance.buy" })
        }
        state={outcome && state ? { ...state, reason: null } : state}
        letter={letter}
        reminder={reminder}
        edits={inPlace?.draft?.edits}
      />
      {canvasLink && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-inset bg-paper px-3 py-1.5 text-meta text-ink-2">
          <span className="min-w-0 truncate">Source Canvas: {canvasLink.file.name}</span>
          {navigator && (
            <Button
              type="button"
              size="sm"
              variant="quiet"
              onClick={() => openPiece(navigator, canvasLink.pieceId)}
            >
              <Icon name="dashboard" size="xs" />
              Open in Make
            </Button>
          )}
        </div>
      )}
      {waiting && (!editing || inPlace) && <ChangedInRevision changed={card.changed_in_revision} />}
      {card.place !== "chat" && <FigureSource of={shown.money} />}
      {waiting && card.place !== "chat" && <FigureGoal of={shown.money} />}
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
      {!card.paused_by_rule && card.pause_source === "needs_approval" && (
        <PausedBySetting waiting={waiting} />
      )}
      {waiting && (!spoken || countsInFoot) && recipients.carriesRule && recipients.rule && (
        <AddingRecipients rule={recipients.rule} />
      )}
      {waiting &&
        card.charge &&
        card.kind !== "finance.buy" &&
        card.body.kind !== "credits.spend" && <ChargeShown charge={card.charge} />}
      {waiting && voice.keptOver && !deciding && (
        <KeptYours kept={voice.keptOver} filesOff={voice.takenOff.length > 0} />
      )}
      <VoiceBars voice={voice} waiting={waiting} inFoot={countsInFoot} />
      {waiting && inLink && !counting && <WaitingInLink card={card} deciding={deciding} />}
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
      {waiting && (!counting || countsInFoot) && <Warnings warnings={risksOf(card)} />}
      {waiting && (!counting || countsInFoot) && (
        <WaitingKeys
          card={card}
          face={shown.face}
          voice={voice}
          lit={shown.lit}
          deciding={deciding || countsInFoot}
          counting={countsInFoot ? spoken : null}
          inPlace={inPlace}
          inLink={inLink}
          recipients={recipients}
          decide={decide}
          onYes={shown.send}
          onSaveDraft={() => shown.saveDraft(inPlace?.edits())}
        />
      )}
      {waiting &&
        (!counting || countsInFoot) &&
        !deciding &&
        !inLink &&
        !letter &&
        card.place === "chat" &&
        (card.typed_yes_ok ?? !card.click_only) &&
        shown.lit &&
        alone &&
        card.body.kind !== "auto_review.action" &&
        !card.review_problem &&
        !card.charge?.refused &&
        !asking &&
        voice.settled &&
        (!voice.editing || !!inPlace) && (
          <p
            data-typed-yes-hint=""
            aria-hidden={counting ? "true" : undefined}
            className={cn("m-0 text-faint text-ink-3", counting && "invisible")}
          >
            Or type “yes” in chat
          </p>
        )}
      <AsideOrStuckKeys card={card} deciding={deciding} decide={decide} />
      <DraftProblems card={card} />
      {stuck && card.review_problem && <CardProblem>{card.review_problem}</CardProblem>}
      <CardAfter card={card} problem={problem ?? own.problem} onLine={!!outcome} />
      {card.status !== "pending" && !stuck && <CardFoldEnd />}
      {asking && <AskingParts asking={asking} />}
    </CardFrame>
  );
}

function cardPill({
  card,
  state,
  money,
  announce,
}: {
  card: ApprovalCard;
  state: CardState | null;
  money: CategoryOf;
  announce: boolean;
}): ReactNode {
  const inChat = card.place === "chat";
  if (state)
    return (
      <span role={announce ? "status" : undefined} className="flex flex-none">
        <CardStatePill state={state} worth={inChat ? null : pillWorth(money)} />
      </span>
    );
  return inChat ? null : <CategoryTag {...money} />;
}

function useApprovalCard(part: CardPart, given: CardWorth | undefined, from?: CardFrom | null) {
  const onDecide = useContext(DecideContext);
  const { card: currentCard, deciding } = part;
  const editsNow = useRef<() => CardEdits | undefined>(() => undefined);
  const voice = useCardVoice(currentCard, onDecide, editsNow);
  const card: ApprovalCard = {
    ...voice.reviewedCard,
    ...(currentCard.review_problem !== undefined
      ? { review_problem: currentCard.review_problem }
      : {}),
  };
  const worth = given ?? worthOf(card);
  const { editing, setEditing, spoken } = voice;
  const waiting = card.status === "pending" && !setAside(card);
  useEditingHold(card.id, waiting && voice.edited);
  const stuck = card.lifecycle.status === "failed" && !!card.lifecycle.stuck;
  const lit = useLitCard() === card.id;
  const inLink = card.body.kind === "finance.buy" && card.body.purchase.provider === "link";
  const { off, kept: filesKept } = filesNow(card, voice, deciding || !!spoken);
  const money = {
    financial: card.financial,
    worth,
    estimate: worth ? null : from?.estimate,
    category: card.category,
  };
  const face = faceOf(card, off);
  const inPlace = waiting && !!face?.inPlace;
  const placed = useInPlace((edited) => {
    if (edited && !editing) setEditing(true);
    if (!edited && editing) {
      if (voice.takenOff.length === 0) voice.discardDraft();
      setEditing(false);
    }
  });
  useEffect(() => {
    editsNow.current = () => ({ ...(inPlace ? placed.edits() : {}), ...filesKept });
  });
  const recipients = useRecipientsChoice(card, inPlace ? (placed.draft?.edits ?? {}) : {});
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
    inPlace: inPlace ? placed : null,
    filesKept,
    recipients,
    decide,
    send,
    saveDraft,
  };
}

function useShownCard(card: ApprovalCard, aimNow: boolean) {
  useEffect(() => {
    if (aimNow) aim(card.id);
  }, [aimNow, card.id]);
  const owner = card.execution_id;
  useEffect(() => (owner ? displayExecution(owner) : undefined), [owner]);
}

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
      value={{
        kind: "card",
        id: card.id,
        revision: card.content_revision ?? 1,
        draft: voice.draftOwner,
        off: voice.off,
        onKeptOver: voice.onKeptOver,
      }}
    >
      <fieldset ref={fields} disabled={deciding || !!spoken} className="m-0 min-w-0 border-0 p-0">
        {inPlace && face?.inPlace ? (
          <Fragment key={voice.fresh}>
            {face.inPlace({
              report: inPlace.report,
              onSend,
              marked: revisedLabels(card.changed_in_revision),
            })}
          </Fragment>
        ) : editing && waiting && face?.editor ? (
          <Fragment key={voice.fresh}>
            {face.editor({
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
            })}
          </Fragment>
        ) : (
          <div onClick={editAt} className={editAt ? "cursor-text" : undefined}>
            {face ? face.shown : <RequestShown card={card} />}
          </div>
        )}
      </fieldset>
    </CardDraftContext>
  );
}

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
  counting,
}: {
  counting: Heard | null;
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
  const reconnectLocksKeys = useWaitsOn(card) !== null;
  if (card.body.kind === "auto_review.action")
    return (
      <AutoReviewKeys
        card={card}
        block={card.body.auto_review}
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
        hasApprovalMenu(card) && !reconnectLocksKeys ? (
          <NeedsApprovalMenu
            card={card}
            deciding={deciding}
            allowRecipients={recipients.chosen && recipients.cantAllow === null}
            cantAllow={recipients.cantAllow}
            onAllowRecipients={recipients.choose}
          />
        ) : undefined
      }
      onYes={onYes}
      onChangeHint={voice.changeHint}
      onSendMyself={myself.press}
      onAlwaysAllow={() => decide("always_allow")}
      onNever={() => decide("never")}
      onSaveDraft={onSaveDraft}
      counting={counting}
    />
  );
}

function AsideOrStuckKeys({
  card,
  deciding,
  decide,
}: {
  card: ApprovalCard;
  deciding: boolean;
  decide: (decision: ApprovalDecision) => void;
}) {
  const stuck = card.lifecycle.status === "failed" && !!card.lifecycle.stuck;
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
      {card.status === "pending" ? (
        <EarlierUnsentDraft id={card.id} revision={card.content_revision ?? 1} />
      ) : (
        <SavedUnsentDraft id={card.id} />
      )}
    </>
  );
}

function VoiceBars({
  voice,
  waiting,
  inFoot,
}: {
  voice: ReturnType<typeof useCardVoice>;
  waiting: boolean;
  /** The countdown stands in the card's foot. */
  inFoot: boolean;
}) {
  const { revision, spoken, editing } = voice;
  return (
    <>
      {spoken && waiting && !inFoot && undoFor(spoken) > 0 && (
        <SpokenBar heard={spoken} doing="Sending" />
      )}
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

function WhyNotYet({
  card,
  question,
  refused,
  midChange,
  editing,
  inLink,
}: {
  card: ApprovalCard;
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
