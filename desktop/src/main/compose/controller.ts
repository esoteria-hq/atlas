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
import type { PointPickerPort } from "./point-picker";
import type { ComposePorts } from "./ports";
export type { ComposeHelper, ComposeEngine, ComposeCapsule, ComposePorts } from "./ports";
export type { Bounds };

import {
  type Answer,
  HEARD_MS,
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

export class ComposeController extends ComposeBase {
  private readonly listening: Listening;
  private toldCantSee = false;
  private releasedAt: number | undefined;
  private readonly pressTime = new PressTime();
  private readonly selectionStarted = new WeakSet<Promise<Capture>>();

  constructor(ports: ComposePorts, pointPicker?: PointPickerPort) {
    super(ports, pointPicker);
    this.listening = new Listening({
      helper: ports.helper,
      capsule: {
        show: (view) => this.showListening(view),
        pressed: (at) => ports.capsule.pressed?.(at),
        pressOpen: () => ports.capsule.pressOpen?.(),
        frontWindow: (window) => ports.capsule.frontWindow?.(window),
        get soundsOn() {
          return ports.capsule.soundsOn;
        },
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
      ...(ports.beadAtKeyDown && { beadAtKeyDown: ports.beadAtKeyDown }),
      ...(ports.teach && { teach: ports.teach }),
      onTakeEnded: (end) => {
        this.letGo();
        const phase = this.phase;
        if (phase.kind === "listening") {
          if (end.kind === "quiet" && phase.stood)
            this.bringBack({
              stood: phase.stood,
              cameForward: phase.cameForward === true,
              line: end.line,
            });
          else {
            if (phase.stood) this.leave(phase.stood);
            this.phase = { kind: "idle" };
            ports.capsule.pressOver?.();
          }
        }
        this.syncKeys();
        ports.resetGesture();
      },
      somethingStandsUnder: () => this.phase.kind === "listening" && this.phase.stood !== undefined,
      released: (heard) => {
        this.releasedAt = Date.now();
        this.letGo();
        this.captureSelectionAtRelease();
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
    else this.close();
  }

  /** Closing a streaming answer cancels the in-flight run cleanly. */
  override closePressed(): void {
    if (this.phase.kind === "working") this.stop(this.phase);
    else super.closePressed();
  }

  protected override cancelListening(): void {
    this.listening.cancel();
  }

  protected override submitPoint(
    text: string,
    app: string | null,
    context: Promise<Capture>,
  ): void {
    this.releasedAt = Date.now();
    this.ports.capsule.pressOpen?.();
    void this.run({ text, app, context });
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
    this.pressTime.start();
    this.releasedAt = Date.now();
    this.ports.capsule.pressOpen?.();
    const refusal = this.ports.refusal();
    if (refusal) return this.failWith(refusal.text, refusal.act);
    this.latch(expectedApp === undefined && this.ports.atlasWindow.takesKey());
    if (expectedApp !== undefined) this.captureAtPress(expectedApp);
    return this.pressTime.endedIn(await this.hear(words, expectedApp ?? null));
  }

  private press(keyAt?: number): void {
    if (this.listening.busy) {
      this.ports.resetGesture();
      return;
    }
    const phase = this.phase;
    if (phase.kind === "working") {
      this.ports.resetGesture();
      clearTimeout(phase.timers.still);
      phase.timers.still = setTimeout(() => {
        delete phase.timers.still;
        if (this.phase === phase) this.showWorking(phase);
      }, STILL_MS);
      this.showWorking(phase);
      return;
    }
    this.pressTime.start();
    this.latch(this.ports.atlasWindow.inFront());
    if (this.phase.kind === "listening" && this.phase.inAtlas) {
      this.pressingTold = true;
      this.ports.atlasWindow.pressing?.(true);
    }
    this.listening.handle(
      keyAt === undefined ? { kind: "prepare" } : { kind: "prepare", at: keyAt },
    );
  }

  private latch(atlasInFront: boolean): void {
    let stood = this.shown();
    if (atlasInFront && stood?.kind === "answer" && !stood.card?.view.waiting) {
      this.leave(stood);
      stood = undefined;
    }
    const under = stood?.kind === "answer" && stood.text ? stood.text : undefined;
    const over = stood?.kind === "answer" && stood.card?.view.waiting ? stood : undefined;
    if (stood?.kind === "answer") clearTimeout(stood.tabTimer);
    this.phase = {
      kind: "listening",
      ...(under !== undefined && { under }),
      inAtlas: atlasInFront && stood === undefined,
      ...(over !== undefined && { over }),
      ...(over?.card && { saidTo: over.card.revision }),
      ...(stood && { stood }),
      ...(stood?.context !== undefined && { context: stood.context }),
    };
    stood?.timer.pause();
    this.syncKeys();
  }

  private hear(text: string, app: string | null): Promise<PressOutcome> {
    const phase = this.phase;
    if (phase.kind === "listening" && phase.over)
      return this.onCard(phase.over, text, app, phase.context, phase.saidTo);
    const follow = phase.kind === "listening" && phase.stood !== undefined;
    if (phase.kind === "listening" && phase.stood) this.leave(phase.stood);
    return this.run({
      text,
      app,
      inAtlas: phase.kind === "listening" && phase.inAtlas,
      ...(phase.kind === "listening" && phase.context !== undefined && { context: phase.context }),
      follow,
    });
  }

  private captureAtPress(app: string | null): void {
    const phase = this.phase;
    if (phase.kind !== "listening" || phase.inAtlas) return;
    const kept = phase.context;
    if (kept && phase.stood?.kind !== "answer") return;
    phase.context = this.ports.helper
      .captureScreen(app)
      .then(onlyTheName)
      .then((capture) => {
        const current = this.phase;
        if (
          (current === phase ||
            (current.kind === "working" && current.context === phase.context)) &&
          capture.picture?.kind === "image" &&
          capture.picture.bounds
        )
          this.ports.ring.show(capture.picture.bounds);
        return capture;
      })
      .catch((): Capture => ({}))
      .then((capture) =>
        kept &&
        !isNeverLookCapture(capture) &&
        capture.picture?.kind !== "image" &&
        !capture.targets?.insert
          ? kept
          : capture,
      );
  }

  /** Overlaps browser/app selection capture with STT finalization once the key is released. */
  private captureSelectionAtRelease(): void {
    const phase = this.phase;
    if (phase.kind !== "listening" || phase.inAtlas || phase.over || !phase.context) return;
    const base = phase.context;
    const nextContext = base.then(async (raw) => {
      const capture = onlyTheName({ ...raw, ...(raw.page && { page: { ...raw.page } }) });
      const current = this.phase;
      if (current !== phase && !(current.kind === "working" && current.context === nextContext))
        return capture;
      const selectionTarget = capture.targets?.selection ?? capture.targets?.insert;
      if (!selectionTarget || capture.page?.selection) return capture;
      const selection = await this.ports.helper
        .captureSelection(selectionTarget)
        .catch(() => undefined);
      if (selection !== undefined) capture.page = { ...capture.page, selection };
      return capture;
    });
    this.selectionStarted.add(nextContext);
    phase.context = nextContext;
  }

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
      sessionId: null,
      early: [],
      stopRequested: false,
      questions: [],
      drafted: [],
      stopHearing: () => undefined,
      context,
      follow: false,
      hasTarget: false,
      seen: { state: "none" },
      streamed: "",
      streamedAny: false,
    };
    this.phase = working;
    this.syncKeys();
    this.ports.capsule.show(thinking(working.heard.text));
    return working;
  }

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
    this.reading = false;
    if (!inAtlas && asksWhatNeedsMe(text)) return this.whatNeedsMe(app);
    const working = this.working({ app, context, heard: text });
    working.follow = follow;
    const workingAt = Date.now();
    const there = inAtlas ? await this.toAtlasWindow(working, text) : null;
    if (there) return there;
    if (this.phase !== working) return STOPPED;
    const stopLost = this.ports.engine.onLost(() => this.lost(working));
    working.stopHearing = stopLost;
    const raw = await (inAtlas
      ? this.ports.helper.captureScreen(app).catch((): Capture => ({}))
      : context);
    const capture = onlyTheName({ ...raw, ...(raw.page && { page: { ...raw.page } }) });
    if (this.phase !== working) return STOPPED;
    working.app = capture.app ?? app;
    const selectionAlreadyStarted = !inAtlas && this.selectionStarted.has(context);
    const selectionTarget = capture.targets?.selection ?? capture.targets?.insert;
    if (!selectionAlreadyStarted && selectionTarget && !capture.page?.selection) {
      const selection = await this.ports.helper
        .captureSelection(selectionTarget)
        .catch(() => undefined);
      if (selection !== undefined) capture.page = { ...capture.page, selection };
      if (this.phase !== working) return STOPPED;
    }
    working.context = Promise.resolve(capture);
    working.hasTarget = capture.targets?.insert !== undefined;
    if (
      capture.picture?.kind === "none" &&
      capture.picture.reason === "screen_recording_denied" &&
      !this.toldCantSee
    ) {
      this.toldCantSee = true;
      working.line = CANT_SEE;
    }
    working.seen = inAtlas ? { state: "none" } : (seenOf(capture) ?? { state: "none" });
    if (working.seen.state === "seen" && working.line === null)
      working.line = lookingAt(working.seen.name);
    working.going = true;
    const wait = working.heard.until - Date.now();
    if (working.line !== null && working.heard.text && wait > 0) {
      this.ports.capsule.show({
        kind: "working",
        going: true,
        line: null,
        heard: working.heard.text,
      });
      working.timers.heard = setTimeout(() => {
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
          working.seen.state === "none"
            ? "none"
            : working.seen.state === "seen"
              ? "picture"
              : working.seen.why,
        follow: working.follow,
        app: working.app,
      }),
    );
    this.ports.beat("compose.working", sessionId, "", workingAt);
    this.ports.beat("compose.sent", sessionId);
    for (const event of working.early.splice(0)) this.event(working, event);
    return { went: "press" };
  }

  private async toAtlasWindow(working: Working, words: string): Promise<PressOutcome | null> {
    const handOver = this.ports.atlasWindow.hand(words, TAKE_MS);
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
      delete working.dropWords;
      handOver.drop();
      return null;
    }
    const outcome = await within(handOver.outcome, ANSWER_MS);
    if (this.phase !== working) return STOPPED;
    delete working.dropWords;
    if (!outcome) {
      handOver.drop();
      return this.failWith(NOTICES.failed);
    }
    if (outcome.kind === "unhandled") return null;
    this.pressTime.beatPressed(this.ports.beat, null, windowDetail(outcome.kind));
    const { view, cue } = capsuleSays(outcome);
    if (cue) this.ports.capsule.cue(cue);
    this.endWith(view);
    const said = view.kind === "notice" ? view.text : view.kind === "done" ? view.words : null;
    return { went: "window", outcome, notice: said };
  }

  private async onCard(
    over: Answer,
    text: string,
    app: string | null,
    context = over.context,
    saidTo?: number,
  ): Promise<PressOutcome> {
    const card = over.card;
    over.timer.cancel();
    clearTimeout(over.tabTimer);
    const reading = this.working({ app, context });
    const act = card ? await this.readAct(text, card.view.yes) : null;
    if (this.phase !== reading || reading.stopRequested) {
      card?.stop();
      if (this.phase === reading) this.close();
      return STOPPED;
    }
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
    else if (act.verb === "forget_figure") card.forgetFigure();
    else if (decides(act.verb)) card.decide(act.verb, "spoken", saidTo);
    return { went: "card", card: card.view };
  }

  private async readAct(words: string, yesWord: string): Promise<ComposeAppActResult | null> {
    try {
      return await this.ports.engine.appAct(words, yesWord);
    } catch {
      return null;
    }
  }

  private event(working: Working, event: SessionEvent): void {
    if (this.phase !== working) return;
    if (working.sessionId === null) {
      working.early.push(event);
      return;
    }
    if (event.session_id !== working.sessionId) return;
    const outcome = takeEvent(working, event);
    if (outcome?.kind === "complete") this.finish(working, outcome.payload);
    else if (outcome?.kind === "show") this.showWorking(working);
  }

  private finish(working: Working, done: MessageCompletePayload): void {
    clearTimeout(working.timers.still);
    clearTimeout(working.timers.heard);
    this.ports.beat(
      "compose.answered",
      working.sessionId,
      answeredDetail({
        status: done.status,
        shown: working.questions.length
          ? "questions"
          : // A card waits in Needs you, not here, with Atlas's window in front.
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
      sayFailed(done, this.ports.engine, (text, act) => {
        if (this.phase === working) this.failWith(text, act);
      });
      return;
    }
    this.ports.capsule.cue("success");
    const waiting = working.drafted.filter(stillWaiting);
    const proposed = working.drafted.length > 0;
    const line = draftedLine(working.drafted.length, waiting.length);
    if (working.questions.length) {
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
    const text = proposed ? "" : done.text.trim();
    const insertable =
      text !== "" &&
      working.connect === undefined &&
      !done.acted &&
      !done.checked_in &&
      working.hasTarget &&
      toTypeOf(done) !== false;
    const first = this.ports.atlasWindow.inFront() ? undefined : waiting[0];
    const timer = this.clock(first ? CARD_MS : readingMs(text || (line ?? "")));
    const connect = working.connect && { name: working.connect.name, why: working.connect.why };
    const visual = visualOf(done);
    const instant = working.streamedAny && text.length > 0;
    const answer: Answer = {
      kind: "answer",
      sessionId: working.sessionId,
      text,
      insertable,
      app: working.app,
      timer,
      line,
      context: working.context,
      settled: false,
      askMore: false,
      openable: openableOf(done) && working.sessionId !== null,
      instant,
      sheet: {
        ...(visual && { visual: { content: visual, bigger: biggerOf(done) } }),
        ...(!first && connect && { connect }),
      },
      ...(first && { card: this.draftedCard(first, true) }),
    };
    this.phase = answer;
    this.showSeen(working);
    this.teachAskMore();
    this.armTab();
    this.syncKeys();
    this.showAnswer();
  }

  private async whatNeedsMe(app: string | null): Promise<PressOutcome> {
    const working = this.working({ app, context: Promise.resolve({}) });
    const summary = this.ports.needsNow();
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
    const answer: Answer = {
      kind: "answer",
      sessionId: null,
      text,
      insertable: false,
      app,
      timer,
      line: head,
      context: Promise.resolve({}),
      settled: false,
      askMore: false,
      openable: false,
      instant: false,
      sheet: {},
      ...(card && { card: this.draftedCard(card, false) }),
    };
    this.phase = answer;
    this.syncKeys();
    this.showAnswer();
    return { went: "press" };
  }

  private draftedCard(card: ApprovalCard, asked: boolean): DraftedCard {
    const drafted = new DraftedCard(
      card,
      {
        decide: (id, decision, by, revision, spoken) =>
          this.ports.engine.decide(id, decision, by, revision, spoken),
        revise: (id, words, revision) => this.ports.engine.revise(id, words, revision),
        value: (id, figure) => this.ports.engine.value(id, figure),
        onChange: (listener) => this.ports.engine.onCardChange(listener),
        ...(this.ports.engine.onReach && { onReach: this.ports.engine.onReach }),
        show: () => this.showAnswer(),
        cue: (kind) => this.ports.capsule.cue(kind),
        settled: (words) => {
          const phase = this.phase;
          if (phase.kind !== "answer" || phase.card !== drafted) return;
          phase.timer.cancel();
          phase.timer = this.clock(readingMs(words));
        },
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

  private lost(working: Working): void {
    if (this.phase !== working) return;
    if (working.sessionId !== null) {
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

  private stop(working: Working): void {
    if (working.dropWords) working.dropWords();
    else {
      working.stopRequested = true;
      if (working.sessionId !== null) this.ports.engine.interrupt(working.sessionId);
      this.ports.capsule.cue("cancel");
      this.close();
    }
  }

  /** Clicked Insert on an insertable answer: same delivery as Tab. */
  insertPressed(): void {
    void this.insert();
  }

  /**
   * Tab: the answer typed where the user was, or left on the clipboard. Disarmed before anything is
   * awaited, so a held Tab the system repeats finds nothing to do. */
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
      target: capture.targets?.insert ?? null,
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
    this.ports.beat("compose.typed", phase.sessionId, `${delivery.outcome}${where}`);
    this.ports.capsule.cue(delivery.outcome === "left_on_clipboard" ? "clipboard" : "success");
    this.ports.capsule.show(deliveredView(delivery, this.ports.pasteKey));
  }

  protected escapePressed(): void {
    if (this.listeningEscape) this.listeningEscape();
    else if (this.phase.kind === "working") this.stop(this.phase);
    else if (this.phase.kind === "answer" && this.phase.card?.confirming)
      this.phase.card.dropConfirm();
    else this.close("fast");
  }
}
