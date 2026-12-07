// The Compose controller's base: what the press shows now and the keys it holds; controller.ts runs
// the press itself.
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

/** An answer that comes back after a wordless follow-up stands at least this long. */
export const RETURNED_MS = 20_000;

export abstract class ComposeBase {
  protected phase: Phase = { kind: "idle" };
  protected listeningEscape: (() => void) | undefined;
  protected pressingTold = false;
  protected holdsTold = false;
  protected reading = false;

  protected letGo(): void {
    if (!this.pressingTold) return;
    this.pressingTold = false;
    this.ports.atlasWindow.pressing?.(false);
  }

  protected bringBack({
    stood,
    cameForward,
    line,
  }: {
    stood: Shown;
    cameForward: boolean;
    line: string | null;
  }): void {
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

  /** `fast`: Esc or a click away, a quick fade with no furl. */
  protected close(fast?: "fast"): void {
    this.endWith(fast ? { kind: "hidden", closing: "fast" } : { kind: "hidden" });
  }

  protected leaveShown(): void {
    const shown = this.shown();
    shown?.timer.cancel();
    if (shown?.kind === "answer") {
      clearTimeout(shown.tabTimer);
      shown.card?.stop();
    }
  }

  protected clock(ms: number): ReadingClock {
    const clock = new ReadingClock(
      ms,
      () => this.close(),
      () => this.showShown(),
    );
    if (this.reading) clock.pause();
    return clock;
  }

  protected showShown(): void {
    if (this.phase.kind === "answer") this.showAnswer();
    else if (this.phase.kind === "questions") this.showQuestions();
  }

  protected showQuestions(): void {
    if (this.phase.kind === "questions") this.ports.capsule.show(questionsView(this.phase));
  }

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
   * stops and goes on. */
  readingPressed(held: boolean): void {
    this.reading = held;
    const shown = this.shown();
    if (held) shown?.timer.pause();
    else shown?.timer.resume();
  }

  protected shown(): Answer | Extract<Phase, { kind: "questions" }> | undefined {
    const phase = this.phase;
    return phase.kind === "answer" || phase.kind === "questions" ? phase : undefined;
  }

  protected endWith(view: CapsuleView): void {
    if (this.phase.kind === "working") clearTimeout(this.phase.still);
    this.leaveShown();
    this.reading = false;
    this.phase = { kind: "idle" };
    this.syncKeys();
    this.ports.capsule.pressOver?.();
    this.ports.capsule.show(view);
  }

  protected syncKeys(): void {
    const phase = this.phase;
    const holds =
      phase.kind === "questions" ||
      (phase.kind === "listening" && phase.stood?.kind === "questions");
    if (holds !== this.holdsTold) {
      this.holdsTold = holds;
      this.ports.atlasWindow.capsuleHolds?.(holds);
    }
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
    if (phase.kind === "answer" && phase.openable && !phase.settled)
      this.ports.door?.arm(() => this.doorPressed());
    else this.ports.door?.disarm();
  }

  /** A mouse button went down at (x, y): outside the capsule, it closes an answer, quickly. */
  click(x: number, y: number): void {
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

  /**
   * Atlas's main window took focus: a card waiting in the capsule leaves, fast and quiet, and waits
   * in Needs you. */
  atlasCameForward(): void {
    const phase = this.phase;
    if (phase.kind === "answer" && phase.card?.view.waiting) this.close("fast");
    else if (phase.kind === "listening" && phase.over) phase.cameForward = true;
  }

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

  protected reviewShown: ((words: string) => void) | undefined;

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

  /** Send clicked in the capsule: the words a press heard go. The capsule takes no Return from the
   * user's apps, so Send is a click. */
  sendPressed(): void {
    if (this.phase.kind === "review") this.phase.decide(true);
  }

  /** The user pressed ✕ or Copy in the capsule. */
  closePressed(): void {
    if (this.phase.kind === "review") this.dropReview();
    else if (this.shown()) this.close();
  }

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

  /** The door, by its key (⌘J) or a click: Atlas's window comes forward on the press's session and
   * the capsule goes, fast. Once. */
  doorPressed(): void {
    const phase = this.phase;
    if (phase.kind !== "answer" || !phase.openable || phase.sessionId === null) return;
    const session = phase.sessionId;
    this.close("fast");
    this.ports.openSession?.(session);
  }

  /** The Connect card's key: the capsule goes, fast, and Atlas's window opens on Connectors. */
  connectPressed(): void {
    if (this.phase.kind !== "answer" || !this.phase.connect) return;
    this.close("fast");
    this.ports.openConnectors?.();
  }

  /** The look row's `Allow`: the capsule goes, fast, and main opens that settings page. */
  seenActPressed(): void {
    const phase = this.phase;
    const act = phase.kind === "answer" ? phase.seen?.act : undefined;
    if (!act) return;
    this.close("fast");
    this.ports.openSettings?.(act);
  }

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

  protected abstract escapePressed(): void;
  protected abstract insert(): Promise<void>;
}
