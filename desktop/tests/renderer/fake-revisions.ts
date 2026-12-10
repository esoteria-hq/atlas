// The fake engine's changes in words (approval.revise, approval.revise_undo), as the engine makes
// them.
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
  /** What the model writes for the user's words: the card changed, or null for nothing to change.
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
        const started = withEdits(card, params.edits);
        const revised = this.rewrite(structuredClone(started), params.words);
        if (!revised) return refuse(failure(UNCHANGED, card));
        this.before.set(card.id, structuredClone(started));
        const lifecycle =
          revised.lifecycle.status === "pending"
            ? revised.lifecycle
            : { status: "pending" as const };
        this.changed({ ...revised, edited: true, status: "pending", lifecycle }, answer);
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
    const { body } = card;
    const words =
      body.kind === "email.send" ||
      body.kind === "slack.send" ||
      body.kind === "notes.append" ||
      body.kind === "imessage.send" ||
      body.kind === "crm.change" ||
      body.kind === "browser.send" ||
      body.kind === "credits.spend" ||
      (body.kind === "sales.quote" && !!body.quote) ||
      (body.kind === "calendar.change" && ["create", "update"].includes(body.calendar.action));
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

function withEdits(card: ApprovalCard, edits: ApprovalReviseParams["edits"]): ApprovalCard {
  if (!edits || card.body.kind !== "email.send") return card;
  const given = edits as EmailEdits;
  const email = { ...card.body.email };
  if (typeof given.subject === "string") email.subject = given.subject;
  if (typeof given.body === "string") email.body = given.body;
  for (const field of ["to", "cc", "bcc"] as const) {
    const addresses = given[field];
    if (addresses) email[field] = addresses;
  }
  return { ...card, body: { ...card.body, email } };
}

function failure(message: string, card: ApprovalCard | undefined): RpcFailure["error"] {
  const decided = card && card.status !== "pending";
  return {
    code: decided ? RPC_ERROR_CODES.ALREADY_DECIDED : RPC_ERROR_CODES.INVALID_PARAMS,
    message,
  };
}

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

function rewritten(card: ApprovalCard, words: string): ApprovalCard | null {
  const day = WEEKDAYS.findIndex((name) => words.toLowerCase().includes(name));
  const { body } = card;
  if (body.kind === "calendar.change" && day >= 0) {
    const moved = (iso: string) => {
      const at = new Date(iso);
      at.setDate(at.getDate() + ((day - at.getDay() + 7) % 7 || 7));
      return at.toISOString();
    };
    body.calendar = {
      ...body.calendar,
      start: moved(body.calendar.start),
      end: moved(body.calendar.end),
    };
    return card;
  }
  const before = JSON.stringify(card);
  switch (body.kind) {
    case "email.send":
      body.email.body = shorter(body.email.body);
      break;
    case "slack.send":
      body.slack = { ...body.slack, text: shorter(body.slack.text) };
      body.slack.markup = body.slack.text;
      break;
    case "notes.append":
      body.note.text = shorter(body.note.text);
      break;
    case "imessage.send":
      body.text_message.text = shorter(body.text_message.text);
      break;
    case "calendar.change":
      body.calendar.description = shorter(body.calendar.description);
      break;
    case "crm.change":
      if (body.crm.note) body.crm.note = shorter(body.crm.note);
      break;
    case "browser.send":
      body.browser.fields = body.browser.fields.map((field) => ({
        ...field,
        value: shorter(field.value),
      }));
      break;
    case "credits.spend":
      if (body.spend.count > 1) {
        body.spend.count = Math.ceil(body.spend.count / 2);
        body.spend.estimated_credits = body.spend.count * body.spend.credits_each;
      }
      break;
    default:
      break;
  }
  return JSON.stringify(card) === before ? null : card;
}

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
