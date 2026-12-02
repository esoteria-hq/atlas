// The card a Compose press drafted (or "what needs me?" brought up, which the press didn't draft:
// `asked` false), as the capsule's answer offers it: the user's click, or their
// word said with the Compose key held while it shows, decides it at once through main's own
// connection (`by` pressed or spoken), with no Undo, as Grok's decisions go
// (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md); once it goes the card
// leaves, and the capsule with it, saying nothing of how it went (.scratch/card-system/spec.md
// decision 5). A change said to it rewrites it at once, and a figure said sets its worth at once,
// as on Approvals; either way the card waits again as it now reads. Decided or set aside in
// Approvals while it shows, it offers nothing more and says so; reworded there, it shows as it now
// reads.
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
import { setAside, setAsideWords } from "../../shared/card-outcome";
import { CARD_CHANGED, NEEDS_A_CLICK } from "../../shared/heard-words";
import { NOT_SENT, OUT_OF_REACH, SAY_OUT_OF_REACH_MS } from "../../shared/reach";
import { EngineError, NotSentError, reason } from "../../shared/engine-client";
import { preciseMoney, spokenFigure } from "../../shared/money";

/** What the capsule shows of a card: the words its yes sends, whether it takes only a click, and
 * its worth when it has one (P7: its book lights the sheet, its figure ends the summary). */
function wordsOf(
  card: ApprovalCard,
): Pick<CapsuleCard, "summary" | "clickOnly" | "yes" | "book" | "figure"> {
  const worth = card.value;
  return {
    summary: card.summary,
    clickOnly: card.click_only,
    yes: card.yes_word,
    book: worth ? worth.book : null,
    figure: worth ? preciseMoney(worth.amount_cents, worth.currency) : null,
  };
}

export const IN_APPROVALS = "Drafted. It's waiting for you in Needs you.";
const ALREADY_DECIDED = "Already decided in Needs you.";
const NOT_TAKEN = "Atlas couldn't take that. Try again.";
export { NEEDS_A_CLICK } from "../../shared/heard-words";
/** The main window's words for a card changed and waiting again (card-revision.tsx). */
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

export interface DraftedCardPorts {
  /** approval.decide on main's connection, pressed or spoken. */
  decide(
    card: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    expectedRevision?: number,
    /** V7's fields on a spoken decide: `lit: "drafted"` and the confirm id it answers. */
    spoken?: CapsuleSpoken,
  ): Promise<ApprovalCard>;
  /** approval.revise: the card rewritten from the rep's words, still waiting. */
  revise(card: string, words: string, expectedRevision?: number): Promise<ApprovalCard>;
  /** approval.value: the rep's own figure for it. */
  value(card: string, figure: Omit<ApprovalValueParams, "approval_id">): Promise<ApprovalCard>;
  /** The card as the sheet should show it now. */
  show(card: CapsuleCard): void;
  cue(kind: CueKind): void;
  /** The decision is over, its outcome said (`words`): the capsule may close once it is read. */
  settled(words: string): void;
  /** The decision went: the card leaves, and the capsule with it. */
  left(): void;
  /** Hears every card the engine says changed (approval.update), whichever session's; returns
   * the unsubscribe. */
  onChange(listener: (card: ApprovalCard) => void): () => void;
  /** Hears main's connection open (true) and stop being open (false) (P-R202). */
  onReach?(listener: (open: boolean) => void): () => void;
}

/** A send's key naming who it reaches, when the engine names them. */
const yesKeyOf = (card: ApprovalCard): Pick<CapsuleCard, "yesKey"> =>
  card.yes_key ? { yesKey: card.yes_key } : {};

/** One drafted card in the capsule, from the rep's click to what became of it. */
export class DraftedCard {
  private shown: CapsuleCard;
  private over = false;
  /** The engine's confirm id for the question shown, from its 4015 (V7). */
  private confirmId: string | undefined;
  private readonly stopHearing: () => void;
  private readonly stopReach: () => void;
  private confirmTimer: ReturnType<typeof setTimeout> | undefined;
  /** Main's connection has been down, not yet SAY_OUT_OF_REACH_MS. */
  private reachTimer: ReturnType<typeof setTimeout> | undefined;
  /** Its line before Atlas went out of reach, back when Atlas is. */
  private lineBefore: string | null = null;

  /** `asked`: this press drafted it; the card "what needs me?" brings was not asked for (P6). It
   * has no default: a card is never assumed asked for, which would fail open (P-R197). */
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

  get id(): string {
    return this.card.id;
  }

  get view(): CapsuleCard {
    return this.shown;
  }

  /** The version of its words the engine last sent: a spoken word is held to the one it was said
   * to (P-R205). */
  get revision(): number {
    return this.card.content_revision ?? 1;
  }

  /** The user's yes or no, clicked or said: it goes at once. A spoken yes or dismiss decides only
   * a card the press drafted, and a click-only card is approved only in the main window: said
   * otherwise, the card stays as it was and answers that it needs a click. A spoken "not now" sets
   * any card aside. `saidTo`: the revision the card had when the key went down for a spoken word;
   * reworded since, a yes or dismiss decides nothing and the card says it changed (P-R205). */
  decide(decision: CapsuleDecision, by: DecisionBy = "pressed", saidTo?: number): void {
    if (!this.shown.waiting) return;
    // Out of reach its keys wait: nothing is decided, queued or replayed (P-R202).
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
      // A yes confirms the spoken yes being asked about; anything else drops back to the card.
      if (by === "spoken" && decision !== "approve") {
        this.dropConfirm();
        return;
      }
      confirming = by === "spoken";
      this.clearConfirm();
    } else if (by === "spoken" && !this.shown.asked && decision !== "not_now") {
      // A card the user didn't ask for in this press (N6, P6, L5): a spoken yes or dismiss decides
      // nothing, and nothing the engine sends changes that (RN4, merge B2: no confirm opens a way
      // round it). It needs a click, and the click is right there.
      this.update({ outcome: NEEDS_A_CLICK });
      this.ports.cue("error");
      return;
    } else if (by === "spoken" && decision === "approve" && !this.card.click_only) {
      // A card this press drafted, asked for: with the engine's spoken confirm on it, the yes is
      // asked about first ("Send it to Priya?") and only "yes" sends (N6's confirm screen).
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
    // A card the capsule no longer shows is decided all the same.
    this.ports.decide(this.card.id, decision, by, expectedRevision, spoken).then(
      (card) => (decision === "not_now" ? this.setAside(card) : this.left()),
      (error: unknown) => {
        if (!this.confirmRefused(error, spoken, expectedRevision)) this.refused(error);
      },
    );
  }

  /** V7's fields on a spoken decide (batch 3): `lit: "drafted"`, the confirm id it answers (used
   * once) and whether it is the second yes; nothing for a click or an engine without the rule. */
  private spokenFields(by: DecisionBy, confirming: boolean): CapsuleSpoken | undefined {
    const confirmId = this.confirmId;
    this.confirmId = undefined;
    if (by !== "spoken" || (spokenRuleOf(this.card) === "absent" && !confirmId)) return undefined;
    return { lit: "drafted", ...(confirmId && { confirmId }), ...(confirming && { confirming }) };
  }

  /** A spoken decide the engine wants asked about first (4015, V7), as the window does it
   * (REVIEW-1-2 fix C): a first yes opens the confirm from the refusal's own data; a second yes
   * goes once more with its confirm id; any other 4015 needs a click. False for anything else. */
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

  /** The card changed on the engine: it says `doing` meanwhile, then waits again as it now reads
   * saying `done`, or says why not in the engine's words (`refused`). */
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
      // A request that never reached Atlas says so in the window's words (P-R202).
      this.update({
        outcome: code === null ? unreached(error) : refused(reason(error)),
        waiting: true,
      });
      this.ports.cue("error");
    }
  }

  /** The card as the engine now says it stands, changed in Approvals: decided or set aside there,
   * it is offered no more; changed there, it shows as it now reads. While its own request is on
   * its way (nothing offered), that request's answer says how it went, not the update it
   * causes. */
  private changed(card: ApprovalCard): void {
    if (this.over || !this.shown.waiting) return;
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
    // F2: a spoken yes was being confirmed for the card as it read then; changed in what it does
    // or says, that question and its clock go first, so a "yes" never sends what the user didn't
    // hear asked about. A change of its state alone (its money research moving on) keeps it.
    if (this.shown.confirm && reworded) this.clearConfirm();
    this.card = card;
    // F3: the send key names who it reaches as the card now reads, never as it read before.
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

  /** A spoken yes waits for "yes" again, with the engine's question and a clock. */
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

  /** A spoken yes is being confirmed. */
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

  /** Main's connection opened or stopped being open. A drop that heals inside
   * SAY_OUT_OF_REACH_MS changes nothing; past it the card's keys wait and its line says so, in one
   * update; when Atlas is back the keys return with nothing sent (P-R202, the window's RN2). */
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

  /** The yes or no went: its work shows in What Atlas did, so the card says nothing more. */
  private left(): void {
    if (this.over) return;
    this.stop();
    this.ports.cue("success");
    this.ports.left();
  }

  /** Not now went: the card still waits, set aside until the morning, which the capsule says. */
  private setAside(card: ApprovalCard): void {
    if (this.over) return;
    this.card = card;
    const words = card.set_aside_until ? setAsideWords(card.set_aside_until) : "Set aside.";
    this.update({ outcome: words, waiting: false });
    this.stop();
    this.ports.cue("success");
    this.ports.settled(words);
  }

  private refused(error: unknown): void {
    if (this.over) return;
    const code = codeOf(error);
    const decided = code === RPC_ERROR_CODES.ALREADY_DECIDED;
    // Never left this computer: the window's sentence for a press that failed so, nothing done.
    // Lost on the way (no code): out of reach (P-R202). The engine's refusal of a spoken decide on
    // a card not lit for it (4011, V7): it needs a click (P-R204). Else Atlas's refusal.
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

/** What a request that got no answer says: never sent, the window's past-tense sentence; lost on
 * the way, out of reach. */
const unreached = (error: unknown): string =>
  error instanceof NotSentError ? NOT_SENT : OUT_OF_REACH;

/** The engine's error code; null when the request never reached it. */
function codeOf(error: unknown): unknown {
  return typeof error === "object" && error && "code" in error ? error.code : null;
}
