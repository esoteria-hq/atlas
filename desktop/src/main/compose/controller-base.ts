// The Compose controller's base: what the press shows now and the keys it holds; controller.ts runs
// the press itself.
import { randomUUID } from "node:crypto";
import { HeldLine, shownLine } from "../../shared/status-line";
import type { HandOver } from "./atlas-window";
import type { WindowReply } from "../../preload/bridge";
import { within } from "../within";
import type { ComposeAppActResult } from "../../contract/generated";
import type { CapsuleDecision, PointedTarget, PressOutcome } from "../../preload/bridge";
import { plainText } from "../../shared/plain-text";
import { seenRow } from "./seen";
import { type CapsuleView, type NoticeAct, type PressEnd, noticeView } from "../listening";
import {
  ASK_MORE_ANSWERS,
  ASK_MORE_SEEN_MS,
  CARD_MS,
  neverLooksAt,
  RECONNECTING,
  readingMs,
  SETTLED_MS,
  TAB_MS,
} from "./capsule-words";
import type { Capture } from "./context";
import { isNeverLookCapture, onlyTheName } from "./never-look";
import type { PointPickerPort } from "./point-picker";
import type { ComposePorts } from "./ports";
import {
  HEARD_MS,
  thinking,
  type Answer,
  answerView,
  NOTICES,
  NO_POINT,
  type Phase,
  type PointAsk,
  pointAskView,
  pointedOf,
  questionsView,
  type Shown,
  type Working,
  workingView,
} from "./press-phase";
import { ReadingClock } from "./reading-clock";

/** An answer that comes back after a wordless follow-up stands at least this long. */
export const RETURNED_MS = 20_000;
/** How long a picked screen target waits in the capsule before closing if unused. */
const POINT_ASK_MS = 120_000;

export abstract class ComposeBase {
  protected phase: Phase = { kind: "idle" };
  protected listeningEscape: (() => void) | undefined;
  protected pressingTold = false;
  protected holdsTold = false;
  protected reading = false;
  protected autoPointedPending = false;

  protected requestOwner: string | null = null;

  protected bindRequest(): void {
    const owner = this.ports.typingOwner();
    if (this.phase.kind !== "idle" && owner !== this.requestOwner) this.close("fast");
    this.requestOwner = owner;
  }

  protected sameRequest(): boolean {
    if (this.ports.typingOwner() === this.requestOwner) return true;
    this.close("fast");
    return false;
  }

  protected currentRun(working: Working): boolean {
    return this.phase === working && this.sameRequest();
  }

  protected letGo(): void {
    if (!this.pressingTold) return;
    this.pressingTold = false;
    this.ports.atlasWindow.pressing?.(false);
  }

  /** A device can disappear while the user speaks or while an approval is interpreted.
   * Show the result alone. Never use those words to start another press. */
  protected showInterruption(answer: Answer): boolean {
    const text = answer.card?.interruption;
    if (!text) return false;
    answer.timer.cancel();
    clearTimeout(answer.tabTimer);
    delete answer.card;
    this.phase = {
      ...answer,
      text,
      line: null,
      insertable: false,
      openable: false,
      instant: true,
      timer: this.clock(readingMs(text)),
    };
    this.syncKeys();
    this.showAnswer();
    return true;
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
    if (stood.kind === "point-ask") {
      this.phase = { ...stood, line: line ?? null };
      if (!this.reading) stood.timer.resume();
      this.syncKeys();
      this.showPointAsk();
      return;
    }
    if (this.showInterruption(stood)) return;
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

  protected working({
    app,
    context,
    heard = null,
    pointed,
  }: Pick<Working, "app" | "context"> & {
    heard?: string | null;
    pointed?: PointedTarget;
  }): Working {
    const working: Working = {
      kind: "working",
      line: null,
      held: new HeldLine(null, (line) => {
        if (!this.currentRun(working)) return;
        working.line = line === null ? null : shownLine(line);
        if (working.streamed.length > 0) return;
        const wait = working.heard.until - Date.now();
        clearTimeout(working.timers.heard);
        if (working.line !== null && working.heard.text && wait > 0)
          working.timers.heard = setTimeout(() => {
            if (this.phase === working) this.showWorking(working);
          }, wait);
        else this.showWorking(working);
      }),
      timers: {},
      heard: { text: heard?.trim() || null, until: Date.now() + HEARD_MS },
      going: false,
      app,
      turn: null,
      early: [],
      stopRequested: false,
      questions: [],
      drafted: [],
      stopHearing: () => undefined,
      context,
      follow: false,
      destination: "none",
      seen: { state: "none" },
      streamed: "",
      streamedAny: false,
      point: pointed ? { kind: "pointed", target: pointed } : NO_POINT,
    };
    this.phase = working;
    this.syncKeys();
    this.ports.capsule.show({
      ...thinking(working.heard.text, pointed),
      ...(this.ports.writing && { mode: "ask" as const }),
    });
    return working;
  }

  protected showWorking(working: Working): void {
    this.ports.capsule.show(workingView(working));
  }

  protected showAnswer(): void {
    if (this.phase.kind === "answer") this.ports.capsule.show(answerView(this.phase));
  }

  protected failWith(notice: string, act?: NoticeAct): PressOutcome {
    this.ports.beat(
      "compose.failed",
      this.phase.kind === "working" ? (this.phase.turn?.session_id ?? null) : null,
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

  /** An app permission left unanswered in the pill belongs to this exact turn. */
  protected closeShown(): void {
    const phase = this.phase;
    if (phase.kind === "answer" && phase.turn && phase.card?.waitingForAppAccess)
      this.ports.engine.interrupt(phase.turn.session_id, phase.turn.message_id);
    this.close();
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
      () => this.closeShown(),
      () => this.showShown(),
    );
    if (this.reading) clock.pause();
    return clock;
  }

  protected showShown(): void {
    if (this.phase.kind === "answer") this.showAnswer();
    else if (this.phase.kind === "questions") this.showQuestions();
    else if (this.phase.kind === "point-ask") this.showPointAsk();
  }

  protected showQuestions(): void {
    if (this.phase.kind === "questions")
      this.ports.capsule.show(questionsView(this.phase, this.ports.engine.zone?.() ?? null));
  }

  protected showPointAsk(): void {
    if (this.phase.kind === "point-ask") this.ports.capsule.show(pointAskView(this.phase));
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

  protected shown(): Answer | Extract<Phase, { kind: "questions" }> | PointAsk | undefined {
    const phase = this.phase;
    return phase.kind === "answer" || phase.kind === "questions" || phase.kind === "point-ask"
      ? phase
      : undefined;
  }

  protected endWith(view: CapsuleView): void {
    if (this.phase.kind === "picking") this.pointPicker?.cancel();
    if (this.phase.kind === "working") {
      clearTimeout(this.phase.timers.still);
      clearTimeout(this.phase.timers.heard);
      this.phase.held.stop();
      this.phase.stopHearing();
    }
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
      phase.kind === "point-ask" ||
      (phase.kind === "listening" &&
        (phase.stood?.kind === "questions" || phase.stood?.kind === "point-ask"));
    if (holds !== this.holdsTold) {
      this.holdsTold = holds;
      this.ports.atlasWindow.capsuleHolds?.(holds);
    }
    const settled = phase.kind === "answer" && phase.settled;
    if (
      this.listeningEscape ||
      phase.kind === "working" ||
      phase.kind === "picking" ||
      (phase.kind === "answer" && phase.card?.computerGrant) ||
      (this.shown() && !settled)
    )
      this.ports.escape.arm(() => this.escapePressed());
    else this.ports.escape.disarm();
    if (phase.kind === "answer" && phase.insertable)
      this.ports.tab.arm(() => {
        if (this.phase === phase) void this.insert();
      });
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

  protected clearStood(): void {
    if (this.phase.kind !== "listening" || !this.phase.stood) return;
    this.leave(this.phase.stood);
    delete this.phase.stood;
  }

  protected takeEnded(end: PressEnd): void {
    this.letGo();
    const phase = this.phase;
    if (phase.kind === "listening") {
      if (end.kind === "quiet" && phase.stood) {
        this.bringBack({
          stood: phase.stood,
          cameForward: phase.cameForward === true,
          line: end.line,
        });
      } else if (end.kind === "shown" && phase.stood?.kind === "point-ask" && phase.fallbackLine) {
        this.bringBack({
          stood: phase.stood,
          cameForward: false,
          line: phase.fallbackLine,
        });
      } else {
        if (phase.stood) this.leave(phase.stood);
        this.phase = { kind: "idle" };
        this.ports.capsule.pressOver?.();
      }
    }
    this.syncKeys();
    this.ports.resetGesture();
  }

  protected showListening(view: CapsuleView): void {
    if (
      view.kind === "notice" &&
      this.phase.kind === "listening" &&
      this.phase.stood?.kind === "point-ask"
    ) {
      this.phase.fallbackLine = view.text;
      return;
    }
    if (view.kind !== "listening") {
      this.ports.capsule.show(view);
      return;
    }
    const under = this.phase.kind === "listening" ? this.phase.under : undefined;
    const pointed = !view.bead && this.phase.kind === "listening" ? this.phase.pointed : undefined;
    const canPoint = !view.bead && !pointed && this.pointPicker !== undefined;
    const phase = this.phase;
    if (
      canPoint &&
      phase.kind === "listening" &&
      !phase.stood &&
      (this.ports.platform ?? process.platform) === "darwin"
    ) {
      const owner = this.requestOwner;
      if (owner) phase.typing ??= { id: randomUUID(), owner };
    }
    this.ports.capsule.show({
      kind: "listening",
      ...(view.mode && { mode: view.mode }),
      ...(view.bead && { bead: true as const }),
      ...(!pointed && view.teach && { teach: view.teach }),
      ...(view.sheetWidest !== undefined && { sheetWidest: view.sheetWidest }),
      ...(view.sheetTallest !== undefined && { sheetTallest: view.sheetTallest }),
      ...(pointed && { pointed }),
      ...(under && { under }),
      ...(canPoint && { canPoint: true as const }),
      ...(canPoint && phase.kind === "listening" && phase.typing && { typeId: phase.typing.id }),
    });
  }

  /** Point button on the capsule or Point and Chat menu item: hides the capsule, lets the user
   * click or drag a region on screen, then docks that crop in the capsule and auto-listens
   * hands-free (falling back to the typing sheet only if voice fails or catches nothing). */
  async pointStartPressed(): Promise<void> {
    const picker = this.pointPicker;
    if (!picker || this.phase.kind === "picking" || this.phase.kind === "working") return;
    this.clearStood();
    this.cancelListening();
    this.ports.resetGesture();
    this.leaveShown();
    const refusal = this.ports.refusal();
    if (refusal) {
      this.ports.capsule.pressOpen?.();
      this.failWith(refusal.text, refusal.act);
      return;
    }
    this.bindRequest();
    const picking: Phase = { kind: "picking" };
    this.phase = picking;
    this.syncKeys();
    this.ports.capsule.show({ kind: "hidden", closing: "fast" });
    const picked = await picker.pick().catch(() => null);
    if (this.phase !== picking || !this.sameRequest()) return;
    if (!picked) {
      this.close("fast");
      return;
    }
    const app = picked.app?.trim() || "Selected area";
    const raw: Capture = {
      app,
      page: { title: picked.label },
      picture: { kind: "image", image: picked.image, bounds: picked.bounds },
    };
    const safe = onlyTheName(raw);
    if (isNeverLookCapture(safe)) {
      this.ports.capsule.pressOpen?.();
      this.failWith(neverLooksAt(safe.app ?? "this window"));
      return;
    }
    this.ports.ring.show(picked.bounds);
    this.ports.capsule.pressOpen?.();
    const pointAsk: PointAsk = {
      kind: "point-ask",
      app: picked.app,
      label: picked.label,
      thumbnail: picked.thumbnail,
      width: picked.bounds.width,
      height: picked.bounds.height,
      timer: this.clock(POINT_ASK_MS),
      context: Promise.resolve(safe),
    };
    this.phase = pointAsk;
    this.autoPointedPending = true;
    this.startPointListening();
    this.autoPointedPending = false;
    if (this.phase === pointAsk) {
      this.syncKeys();
      this.showPointAsk();
    }
  }

  abstract get state(): string;

  typePressed(id: string): void {
    const phase = this.phase;
    if (
      !id ||
      phase.kind !== "listening" ||
      phase.typing?.id !== id ||
      this.state !== "listening" ||
      phase.typing.owner !== this.ports.typingOwner()
    )
      return;
    // The prompt takes focus. Keep only the press's guarded page context, never its insertion
    // target or a new selection from the now-focused Atlas window.
    const context = (phase.context ?? Promise.resolve<Capture>({})).then(
      ({ app, page, bundleId, picture }): Capture => ({
        ...(app && { app }),
        ...(page && { page }),
        ...(bundleId && { bundleId }),
        picture: picture?.kind === "none" ? picture : { kind: "none", reason: "text_only" },
      }),
    );
    this.cancelListening();
    this.ports.capsule.pressOpen?.();
    this.phase = {
      kind: "point-ask",
      typeId: id,
      owner: phase.typing.owner,
      app: null,
      context,
      timer: this.clock(POINT_ASK_MS),
    };
    this.syncKeys();
    this.showPointAsk();
  }

  typeCancelled(id: string): void {
    const phase = this.phase;
    if (phase.kind === "point-ask" && "typeId" in phase && phase.typeId === id) this.close("fast");
  }

  /** The user typed a prompt in the point-ask sheet and pressed Enter or Ask. */
  pointSubmitted(text: string, id?: string): void {
    if (this.phase.kind !== "point-ask" || typeof text !== "string") return;
    if ("typeId" in this.phase) {
      if (this.phase.typeId !== id) return;
      if (this.phase.owner !== this.ports.typingOwner()) return this.close("fast");
      const refusal = this.ports.refusal();
      if (refusal) {
        this.phase.line = refusal.text;
        this.showPointAsk();
        return;
      }
    } else if (id !== undefined) return;
    const words = text.trim();
    if (!words) return;
    const { app, context } = this.phase;
    const pointed = pointedOf(this.phase);
    this.leave(this.phase);
    this.submitPoint(words, app, context, pointed);
  }

  /** The user answered the questions in the capsule: the answer is their next press. */
  answered(answers: string[]): void {
    if (this.phase.kind !== "questions") return;
    const { app, context } = this.phase;
    this.leave(this.phase);
    this.submitPoint(answers.join("\n"), app, context);
  }

  /** The user pressed ✕ or Copy in the capsule. */
  closePressed(): void {
    if (this.phase.kind === "picking") this.close("fast");
    else if (this.shown()) this.closeShown();
  }

  /** Copy what the user selected in the answer, or the whole answer as plain words. */
  copyPressed(selected?: string): void {
    if (this.phase.kind !== "answer") return;
    const phase = this.phase;
    void this.ports.clipboard.writeText(selected || plainText(phase.text)).catch(() => {
      if (this.phase === phase) {
        phase.line = "Couldn't copy. Your words are kept here.";
        this.showAnswer();
      }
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
    if (this.phase.card.computerGrant) this.phase.card.reviewing();
    else this.close();
    this.ports.openApprovals(card);
  }

  protected showSeen(working: Working): void {
    const phase = this.phase;
    const seen = working.seen;
    if (phase.kind !== "answer" || seen.state === "none") return;
    phase.sheet.seen = seenRow(seen, true);
    if (seen.state !== "unseen" || seen.why !== "no_window") return;
    void this.ports.accessibilityOn().then((on) => {
      if (on || this.phase !== phase) return;
      phase.sheet.seen = seenRow(seen, false);
      this.showAnswer();
    });
  }

  /** The door, by its key (⌘J) or a click: Atlas's window comes forward on the press's session and
   * the capsule goes, fast. Once. */
  doorPressed(): void {
    const phase = this.phase;
    if (phase.kind !== "answer" || !phase.openable || phase.turn === null) return;
    const session = phase.turn.session_id;
    this.close("fast");
    this.ports.openSession(session);
  }

  /** The Connect card's key: the capsule goes, fast, and Atlas's window opens on Connectors. */
  connectPressed(): void {
    if (this.phase.kind !== "answer" || !this.phase.sheet.connect) return;
    this.close("fast");
    this.ports.openConnectors();
  }

  /** The look row's `Allow`: the capsule goes, fast, and main opens that settings page. */
  seenActPressed(): void {
    const phase = this.phase;
    const act = phase.kind === "answer" ? phase.sheet.seen?.act : undefined;
    if (!act) return;
    this.close("fast");
    this.ports.openSettings(act);
  }

  protected releaseWindowReply(): void {
    if (this.phase.kind !== "working" || this.phase.window?.kind !== "following") return;
    this.phase.window.hand.drop("forget");
    this.close("fast");
  }

  /** The window already submitted the ask. Never capture, resubmit or arm Tab for its reply. */
  protected async windowReply(
    working: Working,
    hand: HandOver,
    reply: Promise<WindowReply>,
  ): Promise<void> {
    working.going = true;
    working.window = { kind: "following", hand };
    this.showWorking(working);
    const result = await within(reply, 5 * 60_000);
    if (!this.currentRun(working)) return;
    if (!result) hand.drop("forget");
    if (!result || result.kind === "failed") {
      this.failWith(NOTICES.failed);
      return;
    }
    if (result.kind === "interrupted") return this.close();
    if (result.kind === "done" || !result.text.trim())
      return this.endWith({ kind: "done", words: null });
    clearTimeout(working.timers.still);
    clearTimeout(working.timers.heard);
    working.held.stop();
    this.phase = {
      kind: "answer",
      turn: null,
      text: result.text,
      insertable: false,
      edit: undefined,
      app: null,
      timer: this.clock(readingMs(result.text)),
      line: null,
      context: Promise.resolve({}),
      settled: false,
      askMore: false,
      openable: false,
      instant: false,
      sheet: {},
      point: NO_POINT,
    };
    this.ports.capsule.cue("success");
    this.syncKeys();
    this.showAnswer();
  }

  protected lost(working: Working): void {
    if (!this.currentRun(working)) return;
    if (working.turn !== null) {
      working.held.stop();
      clearTimeout(working.timers.heard);
      clearTimeout(working.timers.still);
      delete working.timers.still;
      working.streamed = "";
      working.streamedAny = false;
      working.line = RECONNECTING;
      this.showWorking(working);
      return;
    }
    working.stopHearing();
    this.failWith(NOTICES.lost);
  }

  protected async readAct(words: string, yesWord: string): Promise<ComposeAppActResult | null> {
    try {
      return await this.ports.engine.appAct(words, yesWord);
    } catch {
      return null;
    }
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
  constructor(
    protected readonly ports: ComposePorts,
    protected readonly pointPicker?: PointPickerPort,
  ) {}

  protected abstract escapePressed(): void;
  protected abstract insert(): Promise<void>;
  protected abstract cancelListening(): void;
  protected abstract startPointListening(): void;
  protected abstract submitPoint(
    text: string,
    app: string | null,
    context: Promise<Capture>,
    pointed?: PointedTarget,
  ): void;
}
