// The card a Compose press drafted, as the capsule's answer offers it: a click or a spoken word
// decides it at once through main's own connection, with no Undo
// (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md).
import {
  confirmAskedOf,
  CONFIRM_MS,
  NEEDS_A_CONFIRM,
  type CapsuleSpoken,
  spokenRuleOf,
} from "../../shared/spoken-rule";
import {
  type ApprovalCard,
  type ApprovalDecision,
  type ApprovalValueParams,
  type Book,
  type DecisionBy,
  RPC_ERROR_CODES,
} from "../../contract/generated";
import type { CapsuleCard, CapsuleDecision, CueKind } from "../../preload/bridge";
import { setAside, setAsideUntilOf, setAsideWords } from "../../shared/card-outcome";
import { CARD_CHANGED, cantForgetFigure, NEEDS_A_CLICK } from "../../shared/heard-words";
import { NOT_SENT, OUT_OF_REACH, SAY_OUT_OF_REACH_MS } from "../../shared/reach";
import { EngineError, NotSentError, reason } from "../../shared/engine-client";
import { preciseMoney, spokenFigure } from "../../shared/money";

function checksVoiceClick(card: ApprovalCard): boolean {
  return (
    card.kind === "auto_review.action" &&
    card.body.kind === "auto_review.action" &&
    card.body.resumes_voice_click === true
  );
}

const MAC_CONNECTION_CHANGED =
  "The connection to this Mac changed. Check the app before starting a new request.";

function interruptedGrant(card: ApprovalCard): string | null {
  if (card.status === "unknown" && checksVoiceClick(card))
    return "The click may have gone through. Check the app before trying again.";
  // This is a server withdrawal. Never render arbitrary device or app text as instructions.
  if (
    card.status === "dismissed" &&
    card.lifecycle.status === "dismissed" &&
    card.lifecycle.decided_by == null &&
    (card.kind === "mac_app.use" || checksVoiceClick(card)) &&
    card.lifecycle.problem === MAC_CONNECTION_CHANGED
  )
    return MAC_CONNECTION_CHANGED;
  return null;
}

function failedVoiceClick(card: ApprovalCard): string {
  if (
    checksVoiceClick(card) &&
    card.body.kind === "auto_review.action" &&
    card.body.mac_accessibility_denied === true
  ) {
    return "A click may have gone through. Check the app first. In System Settings › Privacy & Security › Accessibility, allow this copy of Atlas.";
  }
  return "I couldn’t confirm the click. Check the app.";
}

function wordsOf(
  card: ApprovalCard,
): Pick<CapsuleCard, "summary" | "clickOnly" | "yes" | "book" | "figure"> {
  const worth = card.value;
  return {
    summary: clickSummary(card),
    clickOnly: card.click_only,
    yes: card.yes_word,
    book: worth ? worth.book : null,
    figure: worth ? preciseMoney(worth.amount_cents, worth.currency) : null,
  };
}

/** Name the decision the pill actually offers. Other drafts retain their normal count. */
export function decisionLine(card: ApprovalCard | undefined, line: string | null): string | null {
  if (line !== IN_APPROVALS || !card) return line;
  if (card.kind === "mac_app.use") return "App access for this request";
  return checksVoiceClick(card) ? "Confirm one click" : line;
}

export const IN_APPROVALS = "Drafted. It's waiting for you in Needs you.";
const ALREADY_DECIDED = "Already decided in Needs you.";
const NOT_TAKEN = "Atlas couldn't take that. Try again.";
export { NEEDS_A_CLICK } from "../../shared/heard-words";
const CHANGED = "Changed. It waits for your yes.";

/** Whether a card the press drafted still waits for the user's yes: nobody decided it or set it
 * aside in Needs you while the run worked. */
export const stillWaiting = (card: ApprovalCard): boolean =>
  card.status === "pending" && !setAside(card);

/** The answer's line for a press that drafted `drafted` cards, of which `waiting` still wait, the
 * first of those in the sheet; null when it drafted none. */
export function draftedLine(drafted: number, waiting: number): string | null {
  if (drafted === 0) return null;
  if (waiting === 0) return ALREADY_DECIDED;
  const others = waiting - 1;
  const wait =
    others === 0
      ? "This one waits"
      : others === 1
        ? "The other one waits"
        : `The other ${others} wait`;
  if (waiting < drafted)
    return `Drafted ${drafted}, ${drafted - waiting} already decided. ${wait} in Needs you.`;
  if (waiting === 1) return IN_APPROVALS;
  return `Drafted ${waiting}. ${wait} in Needs you.`;
}

function clickSummary(card: ApprovalCard): string {
  if (!checksVoiceClick(card) || card.body.kind !== "auto_review.action") return card.summary;
  const { lines } = card.body.auto_review;
  const target = lines.find((line) => line.label === "Control")?.value;
  const app = lines.find((line) => line.label === "App")?.value;
  if (!target) return card.summary;
  if (app) return `Click “${target}” in ${app}`;
  return `Click “${target}”`;
}

export interface DraftedCardPorts {
  /** approval.decide on main's connection, pressed or spoken. */
  decide(
    card: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    expectedRevision?: number,
    /** The spoken decide's fields: `lit: "drafted"` and the confirm id it answers. */
    spoken?: CapsuleSpoken,
  ): Promise<ApprovalCard>;
  /** approval.revise: the card rewritten from the user's words, still waiting. */
  revise(card: string, words: string, expectedRevision?: number): Promise<ApprovalCard>;
  /** approval.value: the user's own figure for it. */
  value(card: string, figure: Omit<ApprovalValueParams, "approval_id">): Promise<ApprovalCard>;
  show(card: CapsuleCard): void;
  cue(kind: CueKind): void;
  /** The decision is over, its outcome said (`words`): the capsule may close once it is read. */
  settled(words: string): void;
  /** The decision went: the card leaves, and the capsule with it. */
  left(): void;
  /** A grant resumed this same press on the engine. */
  granted?(session: string): void;
  /** Hears every card the engine says changed (approval.update), whichever session's; returns
   * the unsubscribe. */
  onChange(listener: (card: ApprovalCard) => void): () => void;
  /** Hears main's connection open (true) and stop being open (false). */
  onReach?(listener: (open: boolean) => void): () => void;
}

const yesKeyOf = (card: ApprovalCard): Pick<CapsuleCard, "yesKey"> =>
  card.yes_key ? { yesKey: card.yes_key } : {};

/** One drafted card in the capsule, from the user's click to what became of it. */
export class DraftedCard {
  private shown: CapsuleCard;
  private over = false;
  private interrupted: string | null = null;

  get interruption(): string | null {
    return this.interrupted;
  }
  private confirmId: string | undefined;
  private readonly stopHearing: () => void;
  private readonly stopReach: () => void;
  private confirmTimer: ReturnType<typeof setTimeout> | undefined;
  private reachTimer: ReturnType<typeof setTimeout> | undefined;
  private lineBefore: string | null = null;

  /** `asked`: this press drafted it; the card "what needs me?" brings was not asked for. It has no
   * default: a card is never assumed asked for, which would fail open. */
  constructor(
    private card: ApprovalCard,
    private readonly ports: DraftedCardPorts,
    asked: boolean,
  ) {
    this.stopHearing = ports.onChange((changed) => {
      if (changed.id === this.card.id) this.changed(changed);
    });
    this.stopReach = ports.onReach?.((open) => this.reach(open)) ?? (() => undefined);
    this.shown = {
      id: card.id,
      ...wordsOf(card),
      ...yesKeyOf(card),
      outcome: null,
      waiting: true,
      asked: asked === true,
    };
  }

  get waitingForAppAccess(): boolean {
    return this.computerGrant && this.card.kind === "mac_app.use" && this.shown.waiting;
  }

  get computerGrant(): boolean {
    return (
      !this.over &&
      this.shown.asked &&
      (this.card.kind === "mac_app.use" ||
        this.card.kind === "screen_control.lease" ||
        checksVoiceClick(this.card))
    );
  }

  /** Stop accepting decisions here while the user reviews the grant in the main window. */
  reviewing(): void {
    this.update({ waiting: false, outcome: "Waiting for your decision in Atlas." });
  }

  get id(): string {
    return this.card.id;
  }

  get view(): CapsuleCard {
    return this.shown;
  }

  /**
   * The version of its words the engine last sent: a spoken word is held to the one it was said to.
   */
  get revision(): number {
    return this.card.content_revision ?? 1;
  }

  /** The user's yes or no, clicked or said: it goes at once. A spoken yes or dismiss decides only a
   * card the press drafted, and a click-only card is approved only in the main window; a spoken
   * "not
   * now" sets any card aside. `saidTo`: the revision a spoken word was said to; reworded since, it
   * decides nothing. */
  decide(decision: CapsuleDecision, by: DecisionBy = "pressed", saidTo?: number): void {
    if (this.over || !this.shown.waiting) return;
    if (this.shown.unreached) {
      if (by === "spoken") this.ports.cue("error");
      return;
    }
    if (
      by === "spoken" &&
      decision !== "not_now" &&
      saidTo !== undefined &&
      saidTo !== this.revision
    ) {
      this.update({ outcome: CARD_CHANGED });
      this.ports.cue("error");
      return;
    }
    let confirming = false;
    if (this.shown.confirm) {
      if (by === "spoken" && decision !== "approve") {
        this.dropConfirm();
        return;
      }
      confirming = by === "spoken";
      this.clearConfirm();
    } else if (by === "spoken" && !this.shown.asked && decision !== "not_now") {
      this.update({ outcome: NEEDS_A_CLICK });
      this.ports.cue("error");
      return;
    } else if (by === "spoken" && decision === "approve" && !this.card.click_only) {
      const rule = spokenRuleOf(this.card);
      if (typeof rule === "object") {
        this.askToConfirm(rule);
        return;
      }
    }
    if (decision === "approve" && this.card.click_only) {
      if (by === "spoken") {
        this.update({ outcome: NEEDS_A_CLICK });
        this.ports.cue("error");
      }
      return;
    }
    this.send(decision, by, this.card.content_revision ?? 1, confirming);
  }

  private send(
    decision: ApprovalDecision,
    by: DecisionBy,
    expectedRevision: number,
    confirming = false,
  ): void {
    this.update({ waiting: false, outcome: null });
    const spoken = this.spokenFields(by, confirming);
    this.ports.decide(this.card.id, decision, by, expectedRevision, spoken).then(
      (card) => {
        if (this.over) return;
        if (decision === "not_now") this.setAside(card);
        else if (this.computerGrant && decision === "approve") this.changed(card);
        else this.left();
      },
      (error: unknown) => {
        if (!this.confirmRefused(error, spoken, expectedRevision)) this.refused(error);
      },
    );
  }

  private spokenFields(by: DecisionBy, confirming: boolean): CapsuleSpoken | undefined {
    const confirmId = this.confirmId;
    this.confirmId = undefined;
    if (by !== "spoken" || (spokenRuleOf(this.card) === "absent" && !confirmId)) return undefined;
    return { lit: "drafted", ...(confirmId && { confirmId }), ...(confirming && { confirming }) };
  }

  private confirmRefused(
    error: unknown,
    spoken: CapsuleSpoken | undefined,
    revision: number,
  ): boolean {
    if (this.over || !spoken || codeOf(error) !== NEEDS_A_CONFIRM) return false;
    const asked = confirmAskedOf(error instanceof EngineError ? error.data : undefined);
    if (asked && spoken.confirming && !spoken.confirmId) {
      this.confirmId = asked.confirmId;
      this.send("approve", "spoken", revision, true);
      return true;
    }
    if (asked && asked.question.trim() && !spoken.confirming) {
      const left = asked.expiresAt === null ? CONFIRM_MS : asked.expiresAt - Date.now();
      this.update({ waiting: true });
      this.askToConfirm({ question: asked.question, waitMs: left > 0 ? left : CONFIRM_MS });
      this.confirmId = asked.confirmId;
      return true;
    }
    this.update({ outcome: NEEDS_A_CLICK, waiting: true });
    this.ports.cue("error");
    this.ports.settled(NEEDS_A_CLICK);
    return true;
  }

  /** A change said to it ("make it shorter"): Atlas rewrites it (approval.revise) and it waits
   * again as rewritten, never a second card; nothing decides it meanwhile. */
  async revise(change: string): Promise<void> {
    if (!this.shown.waiting || this.shown.unreached) return;
    await this.change(
      `Heard “${change}”. Changing it…`,
      () => this.ports.revise(this.card.id, change, this.card.content_revision ?? 1),
      CHANGED,
      (why) => why,
    );
  }

  /** The user's own figure for it, said ("it's worth 30k"), in `currency` only when their words
   * named one (else the engine takes the deal's own, or asks which): kept at once
   * (approval.value), and the card waits again. */
  value(amount: number, currency: string | null, book: Book | null): void {
    if (!this.shown.waiting || this.shown.unreached) return;
    const figure = spokenFigure(amount, currency);
    void this.change(
      `Setting it to ${figure}…`,
      () =>
        this.ports.value(this.card.id, {
          amount_cents: Math.round(amount * 100),
          ...(currency ? { currency } : {}),
          ...(book ? { book } : {}),
        }),
      `Set to ${figure}. It waits for your yes.`,
      (why) => `Atlas couldn't set your figure. ${why}`,
    );
  }

  /** "Forget my figure": the user's own figure for it goes (approval.value with none), Atlas's is
   * its figure again, and it waits again; a card with no figure of theirs is refused here. */
  forgetFigure(): void {
    if (!this.shown.waiting || this.shown.unreached) return;
    const cant = cantForgetFigure(this.card);
    if (cant) {
      this.update({ outcome: cant });
      this.ports.cue("error");
      return;
    }
    void this.change(
      "Forgetting your figure…",
      () => this.ports.value(this.card.id, { amount_cents: null }),
      "Forgot your figure. It waits for your yes.",
      (why) => `Atlas couldn't forget your figure. ${why}`,
    );
  }

  private async change(
    doing: string,
    request: () => Promise<ApprovalCard>,
    done: string,
    refused: (why: string) => string,
  ): Promise<void> {
    this.update({ waiting: false, outcome: doing });
    try {
      const card = await request();
      if (this.over) return;
      this.card = card;
      this.update({ ...wordsOf(card), ...yesKeyOf(card), waiting: true, outcome: done });
      this.ports.cue("success");
    } catch (error) {
      if (this.over) return;
      const code = codeOf(error);
      if (code === RPC_ERROR_CODES.ALREADY_DECIDED) {
        this.refused(error);
        return;
      }
      this.update({
        outcome: code === null ? unreached(error) : refused(reason(error)),
        waiting: true,
      });
      this.ports.cue("error");
    }
  }

  /** After an expired event replay, the absence of a receipt is inconclusive. */
  unverified(): void {
    if (this.computerGrant)
      this.interrupt("I couldn’t verify this request. Check the app before trying again.");
  }

  private interrupt(words: string): void {
    this.interrupted = words;
    this.shown = { ...this.shown, waiting: false, outcome: words };
    this.stop();
    this.ports.settled(words);
  }

  private changed(card: ApprovalCard): void {
    if (
      this.over ||
      card.id !== this.card.id ||
      card.session_id !== this.card.session_id ||
      card.kind !== this.card.kind
    )
      return;
    if (this.computerGrant) {
      if (card.status === "sent" && this.ports.granted) {
        this.ports.granted(card.session_id);
        return;
      }
      if (card.status === "sending") {
        const outcome = checksVoiceClick(this.card)
          ? "Checking the result."
          : "Waiting for permission.";
        this.update({ waiting: false, outcome });
        return;
      }
      if (!stillWaiting(card)) {
        const interrupted = interruptedGrant(card);
        if (interrupted) return this.interrupt(interrupted);
        const message =
          card.status === "failed"
            ? checksVoiceClick(this.card)
              ? failedVoiceClick(card)
              : "Atlas couldn't start. Check the request in Atlas."
            : "Permission wasn’t granted.";
        this.update({ waiting: false, outcome: message });
        this.stop();
        this.ports.settled(message);
        return;
      }
    }
    if (!this.shown.waiting) return;
    const words = wordsOf(card);
    const before = wordsOf(this.card);
    const reworded =
      (card.content_revision ?? 1) !== (this.card.content_revision ?? 1) ||
      words.summary !== before.summary ||
      words.clickOnly !== before.clickOnly ||
      words.yes !== before.yes ||
      words.figure !== before.figure ||
      words.book !== before.book ||
      (card.yes_key ?? null) !== (this.card.yes_key ?? null);
    if (this.shown.confirm && reworded) this.clearConfirm();
    this.card = card;
    const { yesKey: _was, ...withoutKey } = this.shown;
    void _was;
    this.shown = { ...withoutKey, ...yesKeyOf(card) };
    if (!stillWaiting(card)) {
      this.update({ outcome: ALREADY_DECIDED, waiting: false });
      this.stop();
      this.ports.settled(ALREADY_DECIDED);
      return;
    }
    if (!reworded) {
      this.update(words);
      return;
    }
    this.update({ ...words, waiting: true });
  }

  private askToConfirm(confirm: { question: string; waitMs: number }): void {
    const { waitMs } = confirm;
    this.update({
      outcome: null,
      confirm: { question: confirm.question, endsAt: Date.now() + waitMs, waitMs },
    });
    this.confirmTimer = setTimeout(() => this.dropConfirm(), waitMs);
  }

  /** The confirm is dropped (another word, Esc, the clock): the card waits as before. */
  dropConfirm(): void {
    this.confirmId = undefined;
    if (!this.shown.confirm) return;
    this.clearConfirm();
    this.update({});
  }

  private clearConfirm(): void {
    clearTimeout(this.confirmTimer);
    const { confirm: _confirm, ...rest } = this.shown;
    void _confirm;
    this.shown = rest;
  }

  get confirming(): boolean {
    return this.shown.confirm !== undefined;
  }

  /** The capsule no longer shows it: what becomes of it isn't said or heard any more. */
  stop(): void {
    this.over = true;
    clearTimeout(this.confirmTimer);
    clearTimeout(this.reachTimer);
    this.stopHearing();
    this.stopReach();
  }

  private reach(open: boolean): void {
    if (this.over) return;
    if (open) {
      clearTimeout(this.reachTimer);
      this.reachTimer = undefined;
      if (!this.shown.unreached) return;
      const { unreached: _was, ...rest } = this.shown;
      void _was;
      this.shown = { ...rest, outcome: this.lineBefore };
      this.ports.show(this.shown);
      return;
    }
    if (this.reachTimer !== undefined || this.shown.unreached) return;
    this.reachTimer = setTimeout(() => {
      this.reachTimer = undefined;
      if (this.over || !this.shown.waiting) return;
      if (this.shown.confirm) this.clearConfirm();
      this.lineBefore = this.shown.outcome;
      this.update({ unreached: true, outcome: OUT_OF_REACH });
    }, SAY_OUT_OF_REACH_MS);
  }

  private left(): void {
    if (this.over) return;
    this.stop();
    this.ports.cue("success");
    this.ports.left();
  }

  private setAside(card: ApprovalCard): void {
    if (this.over) return;
    this.card = card;
    const until = setAsideUntilOf(card);
    const words = until ? setAsideWords(until) : "Set aside.";
    this.update({ outcome: words, waiting: false });
    this.stop();
    this.ports.cue("success");
    this.ports.settled(words);
  }

  private refused(error: unknown): void {
    if (this.over) return;
    const code = codeOf(error);
    const decided = code === RPC_ERROR_CODES.ALREADY_DECIDED;
    const words = decided
      ? ALREADY_DECIDED
      : code === null
        ? unreached(error)
        : code === RPC_ERROR_CODES.NEEDS_A_CLICK
          ? NEEDS_A_CLICK
          : NOT_TAKEN;
    this.update({ outcome: words, waiting: !decided });
    this.ports.cue("error");
    this.ports.settled(words);
  }

  private update(change: Partial<CapsuleCard>): void {
    this.shown = { ...this.shown, ...change };
    this.ports.show(this.shown);
  }
}

const unreached = (error: unknown): string =>
  error instanceof NotSentError ? NOT_SENT : OUT_OF_REACH;

function codeOf(error: unknown): unknown {
  return typeof error === "object" && error && "code" in error ? error.code : null;
}
