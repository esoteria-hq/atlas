// The user's Approve (with their edits) or Dismiss on an approval card, wherever it shows.
import type {
  ApprovalCard,
  ApprovalDecideParams,
  ApprovalDecision,
  DecisionBy,
} from "../../contract/generated";
import { type EngineClient, EngineError } from "../api";
import {
  decisionIdentity,
  definiteRefusal,
  forgetDecision,
  recoverDecision,
  refusedDecision,
  unconfirmedDecision,
} from "./card-decision-receipts";
import type { CardPart } from "./chat-transcript";
import { clearSubmittedDraft, type DraftSubmission } from "./card-drafts";
import { needsPasskey, passkeySigned, type PasskeyPorts, windowPasskeys } from "./card-passkeys";
import {
  CONFIRM_MS,
  confirmAskedOf,
  NEEDS_A_CLICK_CODE,
  NEEDS_A_CONFIRM,
  type SpokenDecide,
  spokenDecideFields,
} from "../../shared/spoken-rule";
import { $needsClick, ask } from "./voice";

export interface CardsShown {
  updateCard(id: string, change: Partial<CardPart>): void;
}

/** The fields of a card the user changed before approving. */
export type CardEdits = NonNullable<ApprovalDecideParams["edits"]>;

export type Decide = (
  cardId: string,
  decision: ApprovalDecision,
  by: DecisionBy,
  edits?: CardEdits,
  expectedRevision?: number,
  decisionId?: string,
  draft?: DraftSubmission,
  allowRecipients?: boolean,
  spoken?: SpokenDecide,
) => void;

/** Send the user's decision on card `id`, pressed or spoken; the card shows it is on its way, then
 * what the engine answered or why it couldn't be decided. Resolves with the card as the engine
 * answered, null when it refused. */
export const cardDecisions =
  (engine: EngineClient, transcript: CardsShown, passkeys: () => PasskeyPorts = windowPasskeys) =>
  async (
    id: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    edits?: CardEdits,
    expectedRevision = 1,
    decisionId?: string,
    draft?: DraftSubmission,
    allowRecipients = false,
    /** A spoken yes on a card whose engine holds the first-three count: how it was lit, and the
     * confirm it answers. Never on a pressed one. */
    spoken?: SpokenDecide,
  ): Promise<ApprovalCard | null> => {
    const identity =
      decisionId ?? decisionIdentity({ cardId: id, decision, revision: expectedRevision });
    transcript.updateCard(id, { deciding: true, problem: null, addPasskey: null });
    const params: ApprovalDecideParams = {
      approval_id: id,
      decision,
      by,
      expected_revision: expectedRevision,
      decision_id: identity,
      ...(edits && Object.keys(edits).length ? { edits } : {}),
      ...(allowRecipients ? { allow_recipients: true } : {}),
    };
    try {
      const card = await spokenDecide(
        (extra) => decidedWithPasskey(engine, { ...params, ...extra }, passkeys),
        by === "spoken" ? spoken : undefined,
        id,
        expectedRevision,
      );
      if (card === null) {
        forgetDecision({ cardId: id, decision, revision: expectedRevision });
        transcript.updateCard(id, {
          deciding: false,
          problem: null,
          addPasskey: { decision, edits },
        });
        return null;
      }
      forgetDecision({ cardId: id, decision, revision: expectedRevision });
      if (card.status !== "pending") clearSubmittedDraft(draft ? { id, draft } : { id });
      transcript.updateCard(id, { card, deciding: false, problem: null });
      return card;
    } catch (error) {
      if (error instanceof SpokenHeld) {
        forgetDecision({ cardId: id, decision, revision: expectedRevision });
        transcript.updateCard(id, { deciding: false, problem: null });
        return null;
      }
      if (definiteRefusal(error)) {
        forgetDecision({ cardId: id, decision, revision: expectedRevision });
        transcript.updateCard(id, { deciding: false, problem: refusedDecision(error) });
        return null;
      }
      const recovered = await recoverDecision({
        engine,
        shown: transcript,
        cardId: id,
        decisionId: identity,
      });
      if (recovered) {
        forgetDecision({ cardId: id, decision, revision: expectedRevision });
        if (recovered.status !== "pending") clearSubmittedDraft(draft ? { id, draft } : { id });
        return recovered;
      }
      unconfirmedDecision({
        engine,
        shown: transcript,
        cardId: id,
        decisionId: identity,
        recovered: (card) => {
          forgetDecision({ cardId: id, decision, revision: expectedRevision });
          if (card.status !== "pending") clearSubmittedDraft(draft ? { id, draft } : { id });
        },
      });
      return null;
    }
  };

async function decidedWithPasskey(
  engine: EngineClient,
  params: ApprovalDecideParams,
  passkeys: () => PasskeyPorts,
): Promise<ApprovalCard | null> {
  try {
    return (await engine.request("approval.decide", params)).card;
  } catch (error) {
    if (!needsPasskey(error)) throw error;
    const signing = await passkeySigned(engine, passkeys(), {
      approvalId: params.approval_id,
      revision: params.expected_revision ?? 1,
      edits: params.edits ?? undefined,
    });
    if (signing.kind === "none_yet") return null;
    if (signing.kind === "not_paid") throw new EngineError(error.code, signing.problem);
    return (await engine.request("approval.decide", { ...params, passkey: signing.passkey })).card;
  }
}

function needsClick(cardId: string): never {
  $needsClick.set(cardId);
  throw new SpokenHeld();
}

/** A spoken decide the engine held back for the card to say why: asked about first, or needing a
 * click. */
export class SpokenHeld extends Error {
  constructor() {
    super("held");
    this.name = "SpokenHeld";
  }
}

/** Sends a spoken decide with its `lit` and `confirm_id`. A second yes the engine answers
 * NEEDS_A_CONFIRM goes once more with the refusal's confirm id, never a third time; a first yes so
 * answered opens the question from the refusal's data. */
export async function spokenDecide(
  send: (extra: Record<string, string>) => Promise<ApprovalCard | null>,
  spoken: SpokenDecide | undefined,
  cardId: string,
  revision: number,
): Promise<ApprovalCard | null> {
  const fields = spokenDecideFields(spoken);
  try {
    return await send(fields);
  } catch (error) {
    if (!spoken || !(error instanceof EngineError)) throw error;
    if (error.code === NEEDS_A_CONFIRM) {
      const asked = confirmAskedOf(error.data);
      if (asked && spoken.confirming && !spoken.confirmId) {
        return await retryConfirmedDecide(send, fields, asked.confirmId, cardId);
      }
      if (asked && asked.question.trim() && !spoken.confirming) {
        const left = asked.expiresAt === null ? CONFIRM_MS : asked.expiresAt - Date.now();
        ask({
          target: cardId,
          question: asked.question,
          waitMs: left > 0 ? left : CONFIRM_MS,
          revision,
          lit: spoken.lit,
          confirmId: asked.confirmId,
        });
        throw new SpokenHeld();
      }
      needsClick(cardId);
    }
    if (error.code === NEEDS_A_CLICK_CODE) needsClick(cardId);
    throw error;
  }
}

async function retryConfirmedDecide(
  send: (extra: Record<string, string>) => Promise<ApprovalCard | null>,
  fields: Record<string, string>,
  confirmId: string,
  cardId: string,
): Promise<ApprovalCard | null> {
  try {
    return await send({ ...fields, confirm_id: confirmId });
  } catch (again) {
    if (again instanceof EngineError && again.code === NEEDS_A_CONFIRM) needsClick(cardId);
    throw again;
  }
}
