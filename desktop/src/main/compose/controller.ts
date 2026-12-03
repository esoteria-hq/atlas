// One Compose press: capture beside listening, route words to Atlas's own window or run them
// against the retained context, then show the answer, questions or drafted card. The capsule's
// follow-up takes priority over the front window; Tab delivers only to its captured destination.
import {
  type ApprovalCard,
  type ComposeAppActResult,
  type MessageCompletePayload,
  type SessionEvent,
} from "../../contract/generated";
import { deliver, deliveredView } from "../dictate/deliver";
import type { GestureAction } from "../hotkeys";
import { ANSWER_MS, capsuleSays, TAKE_MS } from "./atlas-window";
import { Listening, type MicEvent, NOTICES as LISTENING_NOTICES } from "../listening";
import type { Bounds } from "./capture-ring";
import { type Capture, screenOf } from "./context";
import { onlyTheName, isNeverLookCapture } from "./never-look";
import { seenOf } from "./seen";
import { biggerOf, openableOf, toTypeOf, visualOf } from "./engine-fields";
import { answeredDetail, pressedDetail, windowDetail } from "./beat-detail";
export type { Capture } from "./context";
import { cardTakes, decides } from "./card-words";
import { DraftedCard, draftedLine, stillWaiting } from "./drafted-card";
import { plainText } from "../../shared/plain-text";
import { within } from "../within";
import type { PressOutcome } from "../../preload/bridge";
import { HeldLine, shownLine } from "../../shared/status-line";
import {
  CANT_SEE,
  CARD_MS,
  lookingAt,
  QUESTIONS_MS,
  RECONNECTING,
  readingMs,
} from "./capsule-words";
import { ComposeBase } from "./controller-base";
import { PressTime } from "./press-time";
import type { ComposePorts } from "./ports";
export type { ComposeHelper, ComposeEngine, ComposeCapsule, ComposePorts } from "./ports";
export type { Bounds };

import {
  type Answer,
  HEARD_LINE,
  HEARD_MS,
  KEY_STOPS_WORK,
  NOTICES,
  refused,
  sayFailed,
  STILL_MS,
  STOPPED,
  takeEvent,
  thinking,
  type Working,
} from "./press-phase";
import { asksWhatNeedsMe, needsHead, needsText } from "./what-needs-me";
export { HEARD_MS, NOTICES, STILL_MS } from "./press-phase";
export { asksWhatNeedsMe } from "./what-needs-me";

export { RETURNED_MS } from "./controller-base";

/** A follow-up press over another app captures again (P22, FIX-SPEC-PILL ask 49 amends ADR
 * 2026-10-26). A different ruling is this one line. */
const FOLLOW_UP_LOOKS_AGAIN = true;

/** On a Mac, Tab types only into the field the helper proved at the press (P21). A different
 * ruling is this one line. */
const TAB_NEEDS_TARGET = true;

export class ComposeController extends ComposeBase {
  private readonly listening: Listening;
  /** Screen Recording being off is said once per run of the app. */
  private toldCantSee = false;
  /** Whose computer this is: a Mac's capture names its field, Windows' does not (P21). */
  private get platform(): NodeJS.Platform {
    return this.ports.platform ?? process.platform;
  }
  /** When the key was let go for the press now going (P26: release to the answer shown); for an
   * ask with no key to let go (verify-atlas's say, an answer to questions), when it was made. */
  private releasedAt: number | undefined;
  private readonly pressTime = new PressTime();

  constructor(ports: ComposePorts) {
    super(ports);
    this.listening = new Listening({
      helper: ports.helper,
      capsule: {
        show: (view) => this.showListening(view),
        pressed: (at) => ports.capsule.pressed?.(at),
        pressOpen: () => ports.capsule.pressOpen?.(),
        frontWindow: (window) => ports.capsule.frontWindow?.(window),
        cue: (kind) => ports.capsule.cue(kind),
        announce: (words) => ports.capsule.announce?.(words),
        openMic: (takeId) => ports.capsule.openMic(takeId),
        closeMic: (takeId) => ports.capsule.closeMic(takeId),
        dropMic: (takeId) => ports.capsule.dropMic(takeId),
      },
      openVoice: ports.openVoice,
      escape: {
        arm: (onEscape) => {
          this.listeningEscape = onEscape;
          this.syncKeys();
        },
        disarm: () => {
          this.listeningEscape = undefined;
          this.syncKeys();
        },
      },
      newPressId: ports.newPressId,
      refusal: ports.refusal,
      beadAtKeyDown: ports.beadAtKeyDown,
      teach: ports.teach,
      onTakeEnded: (quiet, line) => {
        this.letGo();
        const phase = this.phase;
        if (phase.kind === "listening") {
          // A follow-up that said nothing loses nothing: what stood comes back (P-R201).
          if (quiet && phase.stood) this.bringBack(phase.stood, phase.cameForward === true, line);
          else {
            if (phase.stood) this.leave(phase.stood);
            this.phase = { kind: "idle" };
            ports.capsule.pressOver?.();
          }
        }
        this.syncKeys();
        ports.resetGesture();
      },
      stood: () => this.phase.kind === "listening" && this.phase.stood !== undefined,
      released: (heard) => {
        this.releasedAt = Date.now();
        this.letGo();
        this.ports.capsule.show(thinking(heard));
      },
      prepared: (app) => this.captureAtPress(app),
      heard: async (text, app) => {
        void this.hear(text, app);
      },
    });
  }

  /** A press is listening: the Dictate key waits until it ends. */
  get listeningNow(): boolean {
    return this.listening.busy;
  }

  /** Compose has the capsule: listening, working, or showing an answer or questions. */
  get active(): boolean {
    return this.listening.busy || this.phase.kind !== "idle";
  }

  get state() {
    if (!this.listening.busy) return this.phase.kind;
    return this.listening.state === "working" ? "finishing" : this.listening.state;
  }

  handle(action: GestureAction): void {
    if (action.kind === "prepare") this.press(action.at);
    else this.listening.handle(action);
  }

  /** Drop whatever Compose is doing: a press listening, a run (stopped), an answer. */
  cancel(): void {
    this.listening.cancel();
    if (this.phase.kind === "working") this.stop(this.phase);
    else if (this.phase.kind === "review") this.dropReview();
    else this.close();
  }

  micEvent(event: MicEvent): void {
    this.listening.micEvent(event);
  }

  /** A verify-only finished press. An expected app must be in front before capture; without
   * one, Atlas's page takes the words. The physical key and microphone are not driven. */
  async said(words: string, expectedApp?: string): Promise<PressOutcome> {
    if (this.listening.busy || this.phase.kind === "working")
      return { went: "nothing", notice: NOTICES.busy };
    if (expectedApp !== undefined) {
      const [secure, { app }] = await Promise.all([
        this.ports.helper.secureInputOn(),
        this.ports.helper.frontmost(),
      ]);
      if (secure) return { went: "nothing", notice: LISTENING_NOTICES.secureInput };
      if (app !== expectedApp)
        throw new Error(`Expected ${expectedApp} in front; found ${app ?? "no app"}`);
    }
    // verify-atlas's say is a press the user started (P13), timed as the key's is.
    this.pressTime.start();
    this.releasedAt = Date.now();
    this.ports.capsule.pressOpen?.();
    const refusal = this.ports.refusal();
    if (refusal) return this.failWith(refusal.text, refusal.act);
    this.latch(expectedApp === undefined && this.ports.atlasWindow.takesKey());
    if (expectedApp !== undefined) this.captureAtPress(expectedApp);
    return this.pressTime.endedIn(await this.untilHeld(this.hear(words, expectedApp ?? null)));
  }

  /** The rep answered the questions in the capsule: the answer is their next press. */
  answered(answers: string[]): void {
    if (this.phase.kind !== "questions") return;
    const { app, context } = this.phase;
    this.releasedAt = Date.now();
    this.close();
    void this.run({ text: answers.join("\n"), app, context });
  }

  private press(keyAt?: number): void {
    const phase = this.phase;
    if (phase.kind === "working") {
      this.ports.resetGesture();
      if (KEY_STOPS_WORK) {
        // The key while Atlas works stops it, and this press listens to nothing.
        this.stop(phase);
        return;
      }
      // Nothing is lost: the bar says Atlas is still on the last ask, then shows its Status line
      // again; no sound, nothing stopped. Esc alone stops work.
      clearTimeout(phase.still);
      phase.still = setTimeout(() => {
        phase.still = undefined;
        if (this.phase === phase) this.showWorking(phase);
      }, STILL_MS);
      this.showWorking(phase);
      return;
    }
    // A new press says the words again: those held for review go unsent.
    if (phase.kind === "review") phase.decide(false);
    this.pressTime.start();
    this.latch(this.ports.atlasWindow.inFront());
    // Inside Atlas the lit card's light answers the key while it is down (P12); over another app,
    // the ring does.
    if (this.phase.kind === "listening" && this.phase.inAtlas) {
      this.pressingTold = true;
      this.ports.atlasWindow.pressing?.(true);
    }
    this.listening.handle(
      keyAt === undefined ? { kind: "prepare" } : { kind: "prepare", at: keyAt },
    );
  }

  /** The key went down: where the words go is settled now. The capsule comes first while what it
   * shows holds the words: questions, or a drafted card waiting (acted on first), with Atlas's
   * window in front or not. An answer alone holds them only over another app; with Atlas's window
   * in front the window takes them and the answer leaves (P-R199 b). */
  private latch(atlasInFront: boolean): void {
    let stood = this.shown();
    // With Atlas's window in front, an answer alone does not hold the key: the window takes it,
    // and the answer leaves at this press (P-R199 b). Questions and a waiting card keep it.
    if (atlasInFront && stood?.kind === "answer" && !stood.card?.view.waiting) {
      this.leave(stood);
      stood = undefined;
    }
    const under = stood?.kind === "answer" && stood.text ? stood.text : undefined;
    // A drafted card waiting in the answer is what the words act on first: it stays followed.
    const over = stood?.kind === "answer" && stood.card?.view.waiting ? stood : undefined;
    // What stood is kept, its clock stopped and Tab given back, until the words say whether it is
    // followed up (P-R201).
    if (stood?.kind === "answer") clearTimeout(stood.tabTimer);
    this.phase = {
      kind: "listening",
      under,
      inAtlas: atlasInFront && stood === undefined,
      over,
      ...(over?.card && { saidTo: over.card.revision }),
      ...(stood && { stood }),
      context: stood?.context,
    };
    // Paused once the phase has moved, so its last-seconds call re-shows nothing.
    stood?.timer.pause();
    this.syncKeys();
  }

  /** The words heard for the press latched: to the capsule's card, Atlas's window or an ordinary
   * press. */
  private hear(text: string, app: string | null): Promise<PressOutcome> {
    const phase = this.phase;
    if (phase.kind === "listening" && phase.over)
      return this.onCard(phase.over, text, app, phase.context, phase.saidTo);
    // Words came: what stood under the press has had its turn.
    const follow = phase.kind === "listening" && phase.stood !== undefined;
    if (phase.kind === "listening" && phase.stood) this.leave(phase.stood);
    return this.run({
      text,
      app,
      inAtlas: phase.kind === "listening" && phase.inAtlas,
      context: phase.kind === "listening" ? phase.context : undefined,
      follow,
    });
  }

  private captureAtPress(app: string | null): void {
    const phase = this.phase;
    if (phase.kind !== "listening" || phase.inAtlas) return;
    // A follow-up looks again (P22): a press over another app always captures, at its own
    // key-down, and the new capture replaces the kept context only when it saw something (a
    // picture or a field), so "warmer" on a draft still works when the helper could not look. An
    // answer to questions keeps its context (ADR 2026-10-26). Follow-ups need the key: the capsule
    // never takes focus, so it cannot be typed into, and a microphone left open after an answer
    // would be Atlas listening unasked. A typed follow-up belongs to the window, through the door
    // (P47).
    const kept = phase.context;
    if (kept && (!FOLLOW_UP_LOOKS_AGAIN || phase.stood?.kind !== "answer")) return;
    phase.context = this.ports.helper
      .captureScreen(app)
      // Only the app's name of a never-look window, checked again here (P-R203): no picture, so no
      // ring.
      .then(onlyTheName)
      .then((capture) => {
        const current = this.phase;
        if (
          (current === phase ||
            (current.kind === "working" && current.context === phase.context)) &&
          capture.image &&
          capture.bounds
        )
          this.ports.ring.show(capture.bounds);
        return capture;
      })
      .catch((): Capture => ({}))
      .then((capture) =>
        kept && !isNeverLookCapture(capture) && !capture.image && !capture.target ? kept : capture,
      );
  }

  /** Atlas is working on the rep's words from now: the capsule says so, Esc stops it. */
  private working({
    app,
    context,
    heard = null,
  }: Pick<Working, "app" | "context"> & { heard?: string | null }): Working {
    const working: Working = {
      kind: "working",
      line: null,
      held: new HeldLine(null, (line) => {
        if (this.phase !== working) return;
        working.line = line === null ? null : shownLine(line);
        // The heard line stays its least time before a Status line replaces it.
        const wait = working.heardUntil - Date.now();
        clearTimeout(working.heardTimer);
        if (working.line !== null && wait > 0)
          working.heardTimer = setTimeout(() => {
            if (this.phase === working) this.showWorking(working);
          }, wait);
        else this.showWorking(working);
      }),
      heard: HEARD_LINE && heard?.trim() ? heard.trim() : null,
      heardUntil: Date.now() + HEARD_MS,
      going: false,
      app,
      early: [],
      stopRequested: false,
      drafted: [],
      stopHearing: () => undefined,
      context,
    };
    this.phase = working;
    this.syncKeys();
    this.ports.capsule.show(thinking(working.heard));
    return working;
  }

  /** Resolves once the press is sent, or with why it wasn't. */
  private async run({
    text,
    app,
    inAtlas = false,
    context = Promise.resolve({}),
    follow = false,
  }: {
    text: string;
    app: string | null;
    inAtlas?: boolean;
    context?: Promise<Capture>;
    follow?: boolean;
  }): Promise<PressOutcome> {
    // Over any other app, "what needs me?" is answered from Needs you, never sent as a request.
    if (!inAtlas && this.ports.needsNow && asksWhatNeedsMe(text)) return this.whatNeedsMe(app);
    // The final words replace the last partial in the heard line (P10).
    const working = this.working({ app, context, heard: text });
    working.follow = follow;
    const workingAt = Date.now();
    const there = inAtlas ? await this.toAtlasWindow(working, text) : null;
    if (there) return there;
    if (this.phase !== working) return STOPPED;
    if (!working.reviewed && !(await this.review(working, text))) return STOPPED;
    const stopLost = this.ports.engine.onLost(() => this.lost(working));
    working.stopHearing = stopLost;
    const capture = onlyTheName({
      ...(await (inAtlas ? this.ports.helper.captureScreen(app).catch(() => ({})) : context)),
    });
    if (this.phase !== working) return STOPPED;
    working.app = capture.app ?? app;
    const selectionTarget = capture.selectionTarget ?? capture.target;
    if (selectionTarget && !capture.selection) {
      capture.selection = await this.ports.helper
        .captureSelection(selectionTarget)
        .catch(() => undefined);
      if (this.phase !== working) return STOPPED;
    }
    working.context = Promise.resolve(capture);
    working.hasTarget = capture.target !== undefined;
    if (capture.noImage === "screen_recording_denied" && !this.toldCantSee) {
      this.toldCantSee = true;
      working.line = CANT_SEE;
    }
    // What the press looked at (P17): the desktop knows the picture was taken and sent; whether
    // the engine kept it is engine ask 41. None for a press about Atlas's own window.
    working.seen = inAtlas ? null : seenOf(capture);
    if (working.seen?.state === "seen" && working.line === null)
      working.line = lookingAt(working.seen.name);
    working.going = true;
    // What Atlas heard keeps its least time before `Looking at` replaces it (P10, P25).
    const wait = working.heardUntil - Date.now();
    if (working.line !== null && working.heard && wait > 0) {
      this.ports.capsule.show({ kind: "working", going: true, line: null, heard: working.heard });
      working.heardTimer = setTimeout(() => {
        if (this.phase === working) this.showWorking(working);
      }, wait);
    } else this.showWorking(working);
    const stopEvents = this.ports.engine.onEvent((event) => this.event(working, event));
    working.stopHearing = () => {
      stopLost();
      stopEvents();
    };
    let sessionId: string;
    try {
      sessionId = await this.ports.engine.submit(text, screenOf(capture));
    } catch (error) {
      if (this.phase !== working) return STOPPED;
      working.stopHearing();
      return this.failWith(refused(error));
    }
    working.sessionId = sessionId;
    if (working.stopRequested) {
      this.ports.engine.interrupt(sessionId);
      return STOPPED;
    }
    this.pressTime.beatPressed(
      this.ports.beat,
      sessionId,
      pressedDetail({
        where: "app",
        look:
          working.seen == null
            ? "none"
            : working.seen.state === "seen"
              ? "picture"
              : working.seen.why,
        follow: working.follow === true,
        app: working.app,
      }),
    );
    this.ports.beat?.("compose.working", sessionId, "", workingAt);
    this.ports.beat?.("compose.sent", sessionId);
    for (const event of working.early.splice(0)) this.event(working, event);
    return { went: "press" };
  }

  /** Hands the words to Atlas's window and says what they did there, once the press is over; null
   * when they run as an ordinary press (the window left them, or didn't take them in time: then it
   * is told to drop them, so they are never handled twice). A window that took them and never
   * answers has gone away: the press fails, since it may have acted. */
  private async toAtlasWindow(
    working: Working,
    words: string,
    confirmed = false,
  ): Promise<PressOutcome | null> {
    const handOver = this.ports.atlasWindow.hand(words, TAKE_MS, confirmed);
    working.dropWords = () => {
      handOver.drop();
      this.ports.capsule.cue("cancel");
      this.endWith({ kind: "hidden" });
    };
    const taken = await within(
      handOver.taken.then(() => true),
      TAKE_MS,
    );
    if (this.phase !== working) return STOPPED;
    if (!taken) {
      working.dropWords = undefined;
      handOver.drop();
      return null;
    }
    const outcome = await within(handOver.outcome, ANSWER_MS);
    if (this.phase !== working) return STOPPED;
    working.dropWords = undefined;
    if (!outcome) {
      handOver.drop();
      return this.failWith(NOTICES.failed);
    }
    if (outcome.kind === "unhandled") return null;
    // Words the window would put in as the user's own wait for their Send, then go in as they are.
    if (outcome.kind === "review") {
      if (confirmed) return null;
      if (!(await this.review(working, words))) return STOPPED;
      return this.toAtlasWindow(working, words, true);
    }
    // A press handled in Atlas's window leaves one beat (P26), with no session.
    this.pressTime.beatPressed(this.ports.beat, null, windowDetail(outcome.kind));
    const { view, cue } = capsuleSays(outcome);
    if (cue) this.ports.capsule.cue(cue);
    this.endWith(view);
    const said = view.kind === "notice" ? view.text : view.kind === "done" ? view.words : null;
    return { went: "window", outcome, notice: said };
  }

  /** Words said while the answer's drafted card waited: "approve" or "not now" decide that card
   * (after its Undo, `by: "spoken"`), a change rewrites it and a figure sets its worth (after its
   * Undo too), and the answer shows again with the card still the one card; anything else ("show
   * me the next one" included) runs as a follow-up, with what this press looked at (P22).
   * Resolves once the card says what became of them. */
  private async onCard(
    over: Answer,
    text: string,
    app: string | null,
    context = over.context,
    saidTo?: number,
  ): Promise<PressOutcome> {
    const card = over.card;
    // Its stopped clock is replaced: the card gets its own afresh, or leaves.
    over.timer.cancel();
    clearTimeout(over.tabTimer);
    const reading = this.working({ app, context });
    const act = card ? await this.readAct(text, card.view.yes) : null;
    if (this.phase !== reading || reading.stopRequested) {
      card?.stop();
      if (this.phase === reading) this.close();
      return STOPPED;
    }
    // While a spoken yes is being confirmed, any word but yes only drops it back to the card.
    if (card?.confirming && act?.verb !== "approve") {
      this.phase = { ...over, timer: this.clock(CARD_MS) };
      this.syncKeys();
      card.dropConfirm();
      this.showAnswer();
      return { went: "card", card: card.view };
    }
    if (!card || !act || !cardTakes(act)) {
      card?.stop();
      return this.run({ text, app, context, follow: true });
    }
    this.phase = { ...over, timer: this.clock(CARD_MS) };
    this.syncKeys();
    this.showAnswer();
    if (act.verb === "revise") await card.revise(act.words ?? text);
    else if (act.verb === "value") card.value(act.amount ?? 0, act.currency, act.book);
    else if (decides(act.verb)) card.decide(act.verb, "spoken", saidTo);
    return { went: "card", card: card.view };
  }

  /** What the words ask of the capsule's card; null when they can't be read, so they run as an
   * ordinary press. */
  private async readAct(words: string, yesWord: string): Promise<ComposeAppActResult | null> {
    try {
      return await this.ports.engine.appAct(words, yesWord);
    } catch {
      return null;
    }
  }

  private event(working: Working, event: SessionEvent): void {
    if (this.phase !== working) return;
    if (working.sessionId === undefined) {
      working.early.push(event);
      return;
    }
    if (event.session_id !== working.sessionId) return;
    const done = takeEvent(working, event);
    if (done) this.finish(working, done);
  }

  private finish(working: Working, done: MessageCompletePayload): void {
    this.ports.beat?.(
      "compose.answered",
      working.sessionId ?? null,
      answeredDetail({
        status: done.status,
        shown: working.questions?.length
          ? "questions"
          : // A card waits in Needs you, not here, with Atlas's window in front (P-R199 a).
            working.drafted.some(stillWaiting) && !this.ports.atlasWindow.inFront()
            ? "card"
            : "answer",
        ms: Date.now() - (this.releasedAt ?? Date.now()),
      }),
    );
    if (done.status === "interrupted") {
      this.ports.capsule.cue("cancel");
      this.endWith({ kind: "hidden" });
      return;
    }
    if (done.status === "error") {
      // Unless the user moved on to another press while Settings › Model was read.
      sayFailed(done, this.ports.engine, (text, act) => {
        if (this.phase === working) this.failWith(text, act);
      });
      return;
    }
    this.ports.capsule.cue("success");
    // A card decided in Approvals while the run worked isn't offered: the press's line says so.
    const waiting = working.drafted.filter(stillWaiting);
    const proposed = working.drafted.length > 0;
    const line = draftedLine(working.drafted.length, waiting.length);
    if (working.questions?.length) {
      this.phase = {
        kind: "questions",
        app: working.app,
        timer: this.clock(QUESTIONS_MS),
        context: working.context,
        lead: done.text.trim(),
        questions: working.questions,
        line,
      };
      this.syncKeys();
      this.showQuestions();
      return;
    }
    // A card proposed is said in its one line, not in Atlas's words about it. After an action the
    // answer says what happened, and a Check-in asks whether to keep going: words to read, never
    // to type in.
    const text = proposed ? "" : done.text.trim();
    // Tab only where there is somewhere to type (P21): on a Mac the capture's field (the helper's
    // target); never an answer the engine says is not to type (engine ask 44).
    const insertable =
      text !== "" &&
      // An answer asking to connect an app is not text to type (P20).
      working.connect === undefined &&
      !done.acted &&
      !done.checked_in &&
      (!TAB_NEEDS_TARGET || this.platform !== "darwin" || working.hasTarget === true) &&
      toTypeOf(done) !== false;
    // A card never arrives over Atlas's own window (REVIEW-1-3 F2, P-R199 a): there the answer is
    // its line alone, and the card waits in Needs you.
    const first = this.ports.atlasWindow.inFront() ? undefined : waiting[0];
    // A card waits for a click: up to a minute here, as long as it likes in Approvals.
    const timer = this.clock(first ? CARD_MS : readingMs(text || (line ?? "")));
    const answer = {
      kind: "answer" as const,
      sessionId: working.sessionId ?? null,
      text,
      insertable,
      app: working.app,
      timer,
      line,
      context: working.context,
    };
    const connect = working.connect && { name: working.connect.name, why: working.connect.why };
    const visual = visualOf(done);
    if (visual) Object.assign(answer, { visual, ...(biggerOf(done) && { bigger: true as const }) });
    if (openableOf(done) && answer.sessionId !== null) Object.assign(answer, { openable: true });
    this.phase = first
      ? { ...answer, card: this.draftedCard(first, true) }
      : { ...answer, ...(connect && { connect }) };
    this.showSeen(working);
    this.teachAskMore();
    this.armTab();
    this.syncKeys();
    this.showAnswer();
  }

  /** "What needs me?" over any app (ESO-101): how many things need the user and how many hold
   * Atlas up, and the first in front of them. An approval card is the capsule's card, decided as
   * a drafted one is (its yes or Not now, clicked or said; a click-only one offers Open
   * in Needs you); anything else is named, for Needs you. */
  private async whatNeedsMe(app: string | null): Promise<PressOutcome> {
    const working = this.working({ app, context: Promise.resolve({}) });
    const summary = this.ports.needsNow?.() ?? { count: 0, now: 0, items: [] };
    const head = needsHead(summary);
    const first = summary.items[0];
    let card: ApprovalCard | null | undefined;
    try {
      card = first?.cardId ? await this.ports.engine.card?.(first.cardId) : null;
    } catch (error) {
      if (this.phase !== working) return STOPPED;
      return this.failWith(refused(error));
    }
    if (this.phase !== working) return STOPPED;
    this.ports.capsule.cue("success");
    const text = card ? "" : needsText(first);
    const timer = this.clock(card ? CARD_MS : readingMs(`${head} ${text}`));
    const answer = {
      kind: "answer" as const,
      sessionId: null,
      text,
      insertable: false,
      app,
      timer,
      line: head,
      // Nothing was captured: "what needs me?" never reads the screen.
      context: Promise.resolve({}),
    };
    // A card "what needs me?" brings was not asked for in this press (P6).
    this.phase = card ? { ...answer, card: this.draftedCard(card, false) } : answer;
    this.syncKeys();
    this.showAnswer();
    return { went: "press" };
  }

  /** The first card a press drafted, shown in its answer until the capsule leaves it. */
  private draftedCard(card: ApprovalCard, asked: boolean): DraftedCard {
    const drafted = new DraftedCard(
      card,
      {
        decide: (id, decision, by, revision, spoken) =>
          this.ports.engine.decide(id, decision, by, revision, spoken),
        revise: (id, words, revision) => this.ports.engine.revise(id, words, revision),
        value: (id, figure) => this.ports.engine.value(id, figure),
        onChange: (listener) => this.ports.engine.onCardChange(listener),
        onReach: this.ports.engine.onReach,
        show: () => this.showAnswer(),
        cue: (kind) => this.ports.capsule.cue(kind),
        settled: (words) => {
          const phase = this.phase;
          if (phase.kind !== "answer" || phase.card !== drafted) return;
          phase.timer.cancel();
          phase.timer = this.clock(readingMs(words));
        },
        // The decision went: the check alone, then the capsule leaves (P4).
        left: () => {
          const phase = this.phase;
          if (phase.kind !== "answer" || phase.card !== drafted) return;
          this.endWith({ kind: "done", words: null });
        },
      },
      asked,
    );
    return drafted;
  }

  /** Retain an accepted task while the engine client reconnects and replays. */
  private lost(working: Working): void {
    if (this.phase !== working) return;
    if (working.sessionId !== undefined) {
      this.ports.capsule.show({ kind: "working", going: working.going, line: RECONNECTING });
      return;
    }
    working.stopHearing();
    this.failWith(NOTICES.lost);
  }

  private stop(working: Working): void {
    if (working.dropWords) working.dropWords();
    else if (working.sessionId === undefined) {
      working.stopRequested = true;
      working.stopHearing();
      this.ports.capsule.cue("cancel");
      this.close();
    } else this.ports.engine.interrupt(working.sessionId);
  }

  /** Tab: the answer typed where the user was, or left on the clipboard. It acts once per answer
   * (P-R200): Tab is disarmed before anything is awaited, so a held Tab the system repeats finds
   * nothing to do, and an answer it could not put in comes back without Tab. */
  protected async insert(): Promise<void> {
    const phase = this.phase;
    if (phase.kind !== "answer" || !phase.insertable) return;
    phase.insertable = false;
    clearTimeout(phase.tabTimer);
    this.syncKeys();
    const capture = await phase.context;
    if (this.phase !== phase) return;
    this.close();
    const idle = this.phase;
    const delivery = await deliver({
      text: plainText(phase.text),
      appAtStart: phase.app,
      helper: this.ports.helper,
      clipboard: this.ports.clipboard,
      paste: this.ports.pasteKey,
      target: capture.target ?? null,
      active: () => this.phase === idle,
    });
    if (this.phase !== idle || !delivery) return;
    if (delivery.outcome === null) {
      this.phase = {
        ...phase,
        timer: this.clock(readingMs(phase.text)),
        insertable: false,
        line: delivery.notice ?? null,
      };
      this.syncKeys();
      this.ports.capsule.cue("error");
      this.showAnswer();
      return;
    }
    const where = phase.app ? ` in ${phase.app}` : "";
    this.ports.beat?.("compose.typed", phase.sessionId, `${delivery.outcome}${where}`);
    this.ports.capsule.cue(delivery.outcome === "left_on_clipboard" ? "clipboard" : "success");
    this.ports.capsule.show(deliveredView(delivery, this.ports.pasteKey));
  }

  protected escapePressed(): void {
    if (this.listeningEscape) this.listeningEscape();
    else if (this.phase.kind === "working") this.stop(this.phase);
    else if (this.phase.kind === "review") this.dropReview();
    else if (this.phase.kind === "answer" && this.phase.card?.confirming)
      this.phase.card.dropConfirm();
    else this.close("fast");
  }
}
