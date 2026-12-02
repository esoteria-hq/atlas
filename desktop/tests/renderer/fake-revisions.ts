// The fake engine's changes in words (approval.revise, approval.revise_undo): the card's words
// (a Sales quote's plan, priced afresh) rewritten by `rewrite` in place of the model, kept as an
// edit with the card still waiting, the version before kept for Undo, and approval.update to every
// socket, as the engine does.
import type {
  ApprovalCard,
  ApprovalReviseParams,
  EmailEdits,
  RpcFailure,
} from "../../src/contract/generated";
import { RPC_ERROR_CODES } from "../../src/contract/generated";
import { alreadyDecided } from "./fake-approval-cards-engine";
import type { FakeEngine } from "./fake-engine";

/** As the engine words its refusals (atlas/approvals/revising.py). */
export const NOT_IN_WORDS = "Atlas can't change this card in words: ask Atlas for a new one.";
export const UNCHANGED = "Atlas didn't find anything to change for that. The draft is as it was.";
const NOTHING_TO_UNDO = "There's no change in words to undo on this card.";

export class FakeRevisions {
  /** Every change asked for, in order. */
  readonly asked: ApprovalReviseParams[] = [];
  /** Every Undo asked for, by card id. */
  readonly undone: string[] = [];
  /** What the model writes for the rep's words: the card changed, or null for nothing to change.
   * By default it shortens the card's words, or moves an invite to a weekday the words name. */
  rewrite: (card: ApprovalCard, words: string) => ApprovalCard | null = rewritten;
  /** Set to refuse every change with this reason, as when the model's answer was unusable. */
  refusal: string | null = null;
  private held: Promise<void> | null = null;
  private readonly before = new Map<string, ApprovalCard>();

  constructor(private readonly engine: FakeEngine) {}

  /** The next change waits until the returned function is called, so "Changing it…" shows. */
  holdNext(): () => void {
    let release: () => void = () => undefined;
    this.held = new Promise<void>((done) => {
      release = done;
    });
    return () => release();
  }

  readonly handlers: Pick<FakeEngine["handlers"], "approval.revise" | "approval.revise_undo"> = {
    "approval.revise": (params, { answer, refuse }) => {
      this.asked.push(params);
      const held = this.held;
      this.held = null;
      void (held ?? Promise.resolve()).then(() => {
        const card = this.engine.cards.get(params.approval_id);
        const refused = this.refused(card) ?? this.refusal;
        if (refused || !card) return refuse(failure(refused ?? NOT_IN_WORDS, card));
        // As the engine: the change is made over the user's unsent edits, and Undo goes back to
        // them.
        const started = withEdits(card, params.edits);
        const revised = this.rewrite(structuredClone(started), params.words);
        if (!revised) return refuse(failure(UNCHANGED, card));
        this.before.set(card.id, structuredClone(started));
        this.changed({ ...revised, edited: true, status: "pending" }, answer);
      });
    },
    "approval.revise_undo": ({ approval_id }, { answer, refuse }) => {
      this.undone.push(approval_id);
      const card = this.engine.cards.get(approval_id);
      const before = this.before.get(approval_id);
      if (!card || card.status !== "pending" || !before)
        return refuse(failure(NOTHING_TO_UNDO, card));
      this.before.delete(approval_id);
      this.changed(before, answer);
    },
  };

  private refused(card: ApprovalCard | undefined): string | null {
    if (!card) return NOT_IN_WORDS;
    if (card.status !== "pending") return alreadyDecided(card);
    const words =
      card.email ??
      card.slack ??
      card.note ??
      card.text_message ??
      card.crm ??
      card.browser ??
      card.spend ??
      // A Sales quote's plan, which the engine prices afresh into a new revision.
      card.quote ??
      (card.calendar && ["create", "update"].includes(card.calendar.action));
    return words ? null : NOT_IN_WORDS;
  }

  private changed(card: ApprovalCard, answer: (result: { card: ApprovalCard }) => void) {
    const current = this.engine.cards.get(card.id);
    card.content_revision = (current?.content_revision ?? 1) + 1;
    card.state_revision = (current?.state_revision ?? 1) + 1;
    this.engine.cards.set(card.id, structuredClone(card));
    answer({ card: structuredClone(card) });
    this.engine.publish(card.session_id, "approval.update", { card: structuredClone(card) });
  }
}

/** `card` with the user's unsent email edits, as approval.decide takes them. */
function withEdits(card: ApprovalCard, edits: ApprovalReviseParams["edits"]): ApprovalCard {
  if (!edits || !card.email) return card;
  // An email card's edits are an email's.
  const given = edits as EmailEdits;
  const email = { ...card.email };
  if (typeof given.subject === "string") email.subject = given.subject;
  if (typeof given.body === "string") email.body = given.body;
  for (const field of ["to", "cc", "bcc"] as const) {
    const addresses = given[field];
    if (addresses) email[field] = addresses;
  }
  return { ...card, email };
}

function failure(message: string, card: ApprovalCard | undefined): RpcFailure["error"] {
  const decided = card && card.status !== "pending";
  return {
    code: decided ? RPC_ERROR_CODES.ALREADY_DECIDED : RPC_ERROR_CODES.INVALID_PARAMS,
    message,
  };
}

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

/** The sample model: an invite moved to a weekday the words name, else every words field
 * shorter (and a count halved); null when nothing could change. */
function rewritten(card: ApprovalCard, words: string): ApprovalCard | null {
  const day = WEEKDAYS.findIndex((name) => words.toLowerCase().includes(name));
  if (card.calendar && day >= 0) {
    const moved = (iso: string) => {
      const at = new Date(iso);
      at.setDate(at.getDate() + ((day - at.getDay() + 7) % 7 || 7));
      return at.toISOString();
    };
    card.calendar = {
      ...card.calendar,
      start: moved(card.calendar.start),
      end: moved(card.calendar.end),
    };
    return card;
  }
  const before = JSON.stringify(card);
  if (card.email) card.email.body = shorter(card.email.body);
  if (card.slack) card.slack = { ...card.slack, text: shorter(card.slack.text) };
  if (card.slack) card.slack.markup = card.slack.text;
  if (card.note) card.note.text = shorter(card.note.text);
  if (card.text_message) card.text_message.text = shorter(card.text_message.text);
  if (card.calendar) card.calendar.description = shorter(card.calendar.description);
  if (card.crm?.note) card.crm.note = shorter(card.crm.note);
  if (card.browser)
    card.browser.fields = card.browser.fields.map((field) => ({
      ...field,
      value: shorter(field.value),
    }));
  if (card.spend && card.spend.count > 1) {
    card.spend.count = Math.ceil(card.spend.count / 2);
    card.spend.estimated_credits = card.spend.count * card.spend.credits_each;
  }
  return JSON.stringify(card) === before ? null : card;
}

/** Words made shorter: a letter keeps its greeting, its opening sentence and its sign-off; a line
 * keeps its first sentence, else loses its last clause. */
function shorter(text: string): string {
  const paragraphs = text.split(/\n{2,}/);
  if (paragraphs.length > 2) {
    const [greeting, body, ...rest] = paragraphs;
    const signOff = rest.at(-1) ?? "";
    return [greeting, firstSentence(body ?? ""), signOff].join("\n\n");
  }
  const first = firstSentence(text);
  if (first !== text.trim()) return first;
  const clause = text.replace(
    /,[^,]*([.!?])\s*$|\s+(?:by|after|before|on)\s+[^,.]*([.!?])\s*$/,
    "$1$2",
  );
  return clause;
}

const firstSentence = (text: string) =>
  text.trim().match(/^[\s\S]*?[.!?](?=\s|$)/)?.[0] ?? text.trim();
