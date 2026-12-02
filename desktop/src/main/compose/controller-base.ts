// The Compose controller's base (split out of controller.ts to keep it under the file limit): what
// the press shows now and the keys it holds. The phase, the clock an answer, card or questions
// stand on, ending a press with its last view, Esc, Tab and the door kept in step with the phase,
// and what the user's clicks on the sheet do. controller.ts runs the press itself.
import type { CapsuleDecision, PressOutcome } from "../../preload/bridge";
import { plainText } from "../../shared/plain-text";
import { seenRow } from "./seen";
import { type CapsuleView, type NoticeAct, noticeView } from "../listening";
import { ASK_MORE_ANSWERS, ASK_MORE_SEEN_MS, CARD_MS, SETTLED_MS, TAB_MS } from "./capsule-words";
import type { ComposePorts } from "./ports";
import {
  type Answer,
  answerView,
  type Phase,
  questionsView,
  type Shown,
  thinking,
  type Working,
  workingView,
} from "./press-phase";
import { ReadingClock } from "./reading-clock";

/** An answer that comes back after a wordless follow-up stands at least this long (P-R201). */
export const RETURNED_MS = 20_000;

export abstract class ComposeBase {
  protected phase: Phase = { kind: "idle" };
  /** Listening's own Esc, while it listens. */
  protected listeningEscape: (() => void) | undefined;
  /** Atlas's window was told the key is down (P12): it is told when it lets go. */
  protected pressingTold = false;
  /** Atlas's window was told the capsule holds the words (P-R199 c): told again when it doesn't. */
  protected holdsTold = false;
  /** The user is reading the sheet (P7): a clock made meanwhile starts stopped. */
  protected reading = false;

  /** The key let go, or the press ended: Atlas's window stops answering it. */
  protected letGo(): void {
    if (!this.pressingTold) return;
    this.pressingTold = false;
    this.ports.atlasWindow.pressing?.(false);
  }

  /** What stood under a follow-up press that said nothing, back as it was (P-R201): an answer with
   * no Tab and at least RETURNED_MS on its clock, a waiting card with its CARD_MS afresh,
   * questions with their clock as it was. */
  protected bringBack(stood: Shown, cameForward = false, line?: string): void {
    // A waiting card never comes back over Atlas's own window (REVIEW-1-3 F2): it waits in Needs
    // you, and the capsule leaves fast.
    if (
      stood.kind === "answer" &&
      stood.card?.view.waiting &&
      (cameForward || this.ports.atlasWindow.inFront())
    ) {
      this.leave(stood);
      this.close("fast");
      return;
    }
    if (stood.kind === "questions") {
      this.phase = line ? { ...stood, line } : stood;
      // Still being read, their clock stays stopped (P7).
      if (!this.reading) stood.timer.resume();
      this.syncKeys();
      this.showQuestions();
      return;
    }
    const left = stood.timer.remaining;
    stood.timer.cancel();
    const timer = this.clock(stood.card?.view.waiting ? CARD_MS : Math.max(left, RETURNED_MS));
    this.phase = { ...stood, insertable: false, timer, ...(line && { line }) };
    this.syncKeys();
    this.showAnswer();
  }

  /** What stood under a press goes: its clock, Tab's clock, and any card's outcome it follows. */
  protected leave(stood: Shown): void {
    stood.timer.cancel();
    if (stood.kind === "answer") {
      clearTimeout(stood.tabTimer);
      stood.card?.stop();
    }
  }

  protected showWorking(working: Working): void {
    this.ports.capsule.show(workingView(working));
  }

  protected showAnswer(): void {
    if (this.phase.kind === "answer") this.ports.capsule.show(answerView(this.phase));
  }

  protected failWith(notice: string, act?: NoticeAct): PressOutcome {
    this.ports.beat?.(
      "compose.failed",
      this.phase.kind === "working" ? (this.phase.sessionId ?? null) : null,
      notice,
    );
    this.ports.capsule.cue("error");
    this.endWith(noticeView(notice, act));
    return { went: "nothing", notice };
  }

  /** `fast`: Esc or a click away, a quick fade with no furl (P4). */
  protected close(fast?: "fast"): void {
    this.endWith(fast ? { kind: "hidden", closing: "fast" } : { kind: "hidden" });
  }

  /** The answer or questions showing go: their clock, and any card's outcome they follow. */
  protected leaveShown(): void {
    const shown = this.shown();
    shown?.timer.cancel();
    if (shown?.kind === "answer") {
      clearTimeout(shown.tabTimer);
      shown.card?.stop();
    }
  }

  /** A clock for what shows now: when it runs out the capsule closes; in its last seconds the
   * sheet is told when (P7). Made while the user reads (a card changing under their pointer), it
   * starts stopped, as the clock it replaces was. */
  protected clock(ms: number): ReadingClock {
    const clock = new ReadingClock(
      ms,
      () => this.close(),
      () => this.showShown(),
    );
    if (this.reading) clock.pause();
    return clock;
  }

  /** What shows now, shown again (its clock's hairline, Tab's hint gone). */
  protected showShown(): void {
    if (this.phase.kind === "answer") this.showAnswer();
    else if (this.phase.kind === "questions") this.showQuestions();
  }

  protected showQuestions(): void {
    if (this.phase.kind === "questions") this.ports.capsule.show(questionsView(this.phase));
  }

  /** Tab is the answer's for its first TAB_MS (P7): then it goes back to the apps, and the sheet
   * stops naming it; Copy stays. */
  protected armTab(): void {
    const phase = this.phase;
    if (phase.kind !== "answer" || !phase.insertable) return;
    clearTimeout(phase.tabTimer);
    phase.tabTimer = setTimeout(() => {
      if (this.phase !== phase) return;
      phase.insertable = false;
      this.syncKeys();
      this.showAnswer();
    }, TAB_MS);
  }

  /** The user is reading the sheet (the pointer in it, or text selected), or stopped: its clock
   * stops and goes on (P7). */
  readingPressed(held: boolean): void {
    this.reading = held;
    const shown = this.shown();
    if (held) shown?.timer.pause();
    else shown?.timer.resume();
  }

  /** The answer or the questions showing now, if either is. */
  protected shown(): Answer | Extract<Phase, { kind: "questions" }> | undefined {
    const phase = this.phase;
    return phase.kind === "answer" || phase.kind === "questions" ? phase : undefined;
  }

  protected endWith(view: CapsuleView): void {
    if (this.phase.kind === "working") clearTimeout(this.phase.still);
    this.leaveShown();
    // The sheet goes with the reading in it: the next one's clock runs until it is read.
    this.reading = false;
    this.phase = { kind: "idle" };
    this.syncKeys();
    // The press is over; its last view shows inside its token's linger (P13).
    this.ports.capsule.pressOver?.();
    this.ports.capsule.show(view);
  }

  /** Esc is Compose's while it listens, works or shows something; Tab only while an answer
   * that can be typed in shows. */
  protected syncKeys(): void {
    const phase = this.phase;
    // Questions standing hold the words, a follow-up press over them included (P-R199 c).
    const holds =
      phase.kind === "questions" ||
      (phase.kind === "listening" && phase.stood?.kind === "questions");
    if (holds !== this.holdsTold) {
      this.holdsTold = holds;
      this.ports.atlasWindow.capsuleHolds?.(holds);
    }
    // A settled answer has given Esc back to the user's app (P22).
    const settled = phase.kind === "answer" && phase.settled;
    if (
      this.listeningEscape ||
      phase.kind === "working" ||
      phase.kind === "review" ||
      (this.shown() && !settled)
    )
      this.ports.escape.arm(() => this.escapePressed());
    else this.ports.escape.disarm();
    if (phase.kind === "answer" && phase.insertable) this.ports.tab.arm(() => void this.insert());
    else this.ports.tab.disarm();
    // ⌘J is the door's only while an unsettled sheet with a door shows (P47); settled, closed or
    // at the next press it goes back to the app in front.
    if (phase.kind === "answer" && phase.openable && !phase.settled)
      this.ports.door?.arm(() => this.doorPressed());
    else this.ports.door?.disarm();
  }

  /** A mouse button went down at (x, y): outside the capsule, it closes an answer, quickly. */
  click(x: number, y: number): void {
    // The answer stays while the user works (P22, P-R206): a click outside the sheet and the bar
    // never closes it. Once per answer it settles: Esc and Tab go back to the app, the foot drops
    // its Tab hint, and its clock is at least SETTLED_MS (a waiting card keeps its own 60 s). It
    // then leaves by ✕ or its clock; the next press follows it up over another app, and over
    // Atlas's own window the window takes the key (P-R199 b).
    const phase = this.phase;
    if (phase.kind !== "answer" || phase.settled || this.ports.capsule.contains(x, y)) return;
    phase.settled = true;
    phase.insertable = false;
    clearTimeout(phase.tabTimer);
    if (!phase.card?.view.waiting) {
      const left = phase.timer.remaining;
      phase.timer.cancel();
      phase.timer = this.clock(Math.max(left, SETTLED_MS));
    }
    this.syncKeys();
    this.showAnswer();
  }

  /** Atlas's main window took focus: a card waiting in the capsule leaves, fast and quiet, so the
   * window's lit card is the one thing; it waits in Needs you, as its line says (P-R199 a). */
  atlasCameForward(): void {
    const phase = this.phase;
    if (phase.kind === "answer" && phase.card?.view.waiting) this.close("fast");
    // Over a press listening over a waiting card: the card does not come back if it says nothing
    // (REVIEW-1-3 F2).
    else if (phase.kind === "listening" && phase.over) phase.cameForward = true;
  }

  /** A said press ends where a real one waits for the user: its words held for their Send. */
  protected async untilHeld(hearing: Promise<PressOutcome>): Promise<PressOutcome> {
    const held = new Promise<PressOutcome>((resolve) => {
      this.reviewShown = (shown) => resolve({ went: "review", words: shown });
    });
    try {
      return await Promise.race([hearing, held]);
    } finally {
      this.reviewShown = undefined;
    }
  }

  protected showListening(view: CapsuleView): void {
    const under = this.phase.kind === "listening" ? this.phase.under : undefined;
    this.ports.capsule.show(view.kind === "listening" && under ? { ...view, under } : view);
  }

  /** Told the words a said press holds for review (`said`). */
  protected reviewShown: ((words: string) => void) | undefined;

  /** The words wait in the capsule for the user's Send (clicked); Esc, ✕ or a new press drops
   * them. Resolves true once sent, the press `working` again, or false once dropped. */
  protected review(working: Working, words: string): Promise<boolean> {
    return new Promise((resolve) => {
      const phase = {
        kind: "review" as const,
        words,
        then: working,
        decide: (send: boolean) => {
          if (this.phase !== phase) return;
          if (send) {
            working.reviewed = true;
            this.phase = working;
            this.syncKeys();
            this.ports.capsule.show(thinking(null));
          }
          resolve(send);
        },
      };
      this.phase = phase;
      this.syncKeys();
      this.ports.capsule.show({ kind: "review", words });
      if (this.phase === phase) this.reviewShown?.(words);
    });
  }

  /** Send clicked in the capsule: the words a press heard go. The capsule takes no Return from
   * the user's apps (tests/main/capsule-place.test.ts), so Send is a click. */
  sendPressed(): void {
    if (this.phase.kind === "review") this.phase.decide(true);
  }

  /** The user pressed ✕ or Copy in the capsule. */
  closePressed(): void {
    if (this.phase.kind === "review") this.dropReview();
    else if (this.shown()) this.close();
  }

  /** The words held for review go unsent, and the capsule with them. */
  protected dropReview(): void {
    if (this.phase.kind !== "review") return;
    this.phase.decide(false);
    this.close("fast");
  }

  /** Copy what the user selected in the answer, or the whole answer as plain words. */
  copyPressed(selected?: string): void {
    if (this.phase.kind !== "answer") return;
    const phase = this.phase;
    void this.ports.clipboard.writeText(selected || plainText(phase.text)).catch(() => {
      if (this.phase === phase)
        this.ports.capsule.show({
          kind: "answer",
          text: phase.text,
          insertable: phase.insertable,
          line: "Couldn't copy. Your words are kept here.",
        });
    });
  }

  /** The user clicked Approve or Not now on the card the answer shows. */
  decidePressed(card: string, decision: CapsuleDecision): void {
    if (this.phase.kind === "answer" && this.phase.card?.id === card)
      this.phase.card.decide(decision);
  }

  /** The user clicked Open in Approvals on the (click-only) card the answer shows. */
  openApprovalsPressed(card: string): void {
    if (this.phase.kind !== "answer" || this.phase.card?.id !== card) return;
    this.close();
    this.ports.openApprovals(card);
  }

  /** The answer's look row (P17, P18). With no window, whether the Accessibility switch is on
   * decides the row: read once, and the row redrawn if it is off. */
  protected showSeen(working: Working): void {
    const phase = this.phase;
    const seen = working.seen;
    if (phase.kind !== "answer" || !seen) return;
    phase.seen = seenRow(seen, true);
    if (seen.state !== "unseen" || seen.why !== "no_window" || !this.ports.accessibilityOn) return;
    void this.ports.accessibilityOn().then((on) => {
      if (on || this.phase !== phase) return;
      phase.seen = seenRow(seen, false);
      this.showAnswer();
    });
  }

  /** The door (P47), by its key (⌘J) or a click: Atlas's window comes forward on the press's
   * session and the capsule goes, fast. Once. */
  doorPressed(): void {
    const phase = this.phase;
    if (phase.kind !== "answer" || !phase.openable || phase.sessionId === null) return;
    const session = phase.sessionId;
    this.close("fast");
    this.ports.openSession?.(session);
  }

  /** The Connect card's key (P20): the capsule goes, fast, and Atlas's window opens on
   * Connectors. Nothing is connected from the capsule. */
  connectPressed(): void {
    if (this.phase.kind !== "answer" || !this.phase.connect) return;
    this.close("fast");
    this.ports.openConnectors?.();
  }

  /** The look row's `Allow` (P18): the capsule goes, fast, and main opens that settings page, the
   * same page Settings' This Mac row opens. */
  seenActPressed(): void {
    const phase = this.phase;
    const act = phase.kind === "answer" ? phase.seen?.act : undefined;
    if (!act) return;
    this.close("fast");
    this.ports.openSettings?.(act);
  }

  /** An answer with no card and no Tab hint, while fewer than three have, says how to ask more;
   * it counts once it has shown ASK_MORE_SEEN_MS (P22). */
  protected teachAskMore(): void {
    const phase = this.phase;
    const teach = this.ports.askMore;
    if (phase.kind !== "answer" || !teach || phase.card || phase.insertable || !phase.text) return;
    if (teach.taught() >= ASK_MORE_ANSWERS) return;
    phase.askMore = true;
    setTimeout(() => {
      if (this.phase === phase) teach.count();
    }, ASK_MORE_SEEN_MS);
  }
  constructor(protected readonly ports: ComposePorts) {}

  /** Esc, as the phase now means it (controller.ts). */
  protected abstract escapePressed(): void;
  /** Tab: the answer typed where the user was (controller.ts). */
  protected abstract insert(): Promise<void>;
}
