// Fakes for every port the Compose controller drives, recording what it asked for.
import type { CapsuleSpoken } from "../../src/shared/spoken-rule";
import { NO_NEEDS, type NeedsSummary } from "../../src/shared/needs-summary";
import type {
  ComposeAppActResult,
  ApprovalCard,
  ApprovalDecision,
  ApprovalValueParams,
  ComposeScreen,
  DecisionBy,
  EventPayloads,
  EventType,
  ModelKeyView,
  RunFailure,
  SessionEvent,
} from "../../src/contract/generated";
import {
  type Bounds,
  type Capture,
  ComposeController,
  type ComposeEngine,
  type ComposeHelper,
} from "../../src/main/compose/controller";
import type { AtlasWindowPort, HandOver } from "../../src/main/compose/atlas-window";
import type { CapsuleView, Refusal } from "../../src/main/listening";
import type { NoticeAct, CueKind, HeardOutcome } from "../../src/preload/bridge";
import type { InsertResult } from "../../src/main/dictate/take";
import { FakeClipboard, FakeEscape, FakeVoice } from "./take-harness";

/** When a card Not now set aside comes back: 8am on Oct 17, 2026, this computer's clock. */
export const SET_ASIDE_UNTIL = new Date(2026, 9, 17, 8).getTime() / 1000;

export class FakeComposeHelper {
  secureInput = false;
  /** Front app answers in order; the last one repeats. */
  apps: (string | null)[] = ["Google Chrome"];
  capture: Capture = {
    target: "compose-target",
    app: "Google Chrome",
    title: "Pricing for Q4 - rowan@example.com - Gmail",
    image: { media_type: "image/jpeg", data: "/9j/picture" },
  };
  insertResult: InsertResult = "typed";
  readonly inserted: string[] = [];
  captures = 0;

  secureInputOn = async (): Promise<boolean> => this.secureInput;
  frontmost = async (): Promise<{ app: string | null }> => ({
    app: (this.apps.length > 1 ? this.apps.shift() : this.apps[0]) ?? null,
  });
  captureScreen = async (): Promise<Capture> => {
    this.captures += 1;
    return this.capture;
  };
  captureSelection: ComposeHelper["captureSelection"] = async () => undefined;
  insertText = async ({ text }: { text: string }): Promise<InsertResult> => {
    this.inserted.push(text);
    return this.insertResult;
  };
  paste = async (): Promise<boolean> => true;
}

export class FakeComposeCapsule {
  readonly views: CapsuleView[] = [];
  readonly mic: string[] = [];
  /** Where the capsule sits on screen, for clicks. */
  bounds = { x: 500, y: 800, width: 520, height: 200 };
  onCloseMic: (takeId: string) => void = () => undefined;

  get view(): CapsuleView | undefined {
    return this.views.at(-1);
  }

  /** Every sound the capsule played, in order. */
  readonly cues: CueKind[] = [];

  /** Called with each view as it shows (the harness sends a review at once unless told not to). */
  onShow: (view: CapsuleView) => void = () => undefined;

  show = (view: CapsuleView): void => {
    this.views.push(view);
    this.onShow(view);
  };
  cue = (kind: CueKind): void => {
    this.cues.push(kind);
  };
  openMic = (takeId: string): void => {
    this.mic.push(`open ${takeId}`);
  };
  closeMic = (takeId: string): void => {
    this.mic.push(`close ${takeId}`);
    this.onCloseMic(takeId);
  };
  dropMic = (takeId: string): void => {
    this.mic.push(`drop ${takeId}`);
  };
  contains = (x: number, y: number): boolean => {
    const { x: left, y: top, width, height } = this.bounds;
    return x >= left && x < left + width && y >= top && y < top + height;
  };
}

/** The engine as Compose reaches it: presses recorded, the run's events sent by the test. */
export class FakeComposeEngine implements ComposeEngine {
  readonly presses: { instruction: string; screen: ComposeScreen }[] = [];
  readonly interrupted: string[] = [];
  /** Set to refuse the next press with this error. */
  refusal: Error | undefined;
  private readonly listeners = new Set<(event: SessionEvent) => void>();
  private readonly lostListeners = new Set<() => void>();
  private seq = 0;
  sessionId = "compose-1";
  /** Each decision the capsule made on a card, in order. */
  readonly decisions: { card: string; decision: ApprovalDecision; by: DecisionBy }[] = [];
  /** The card version each of those decisions was made on, in the same order. */
  readonly decidedRevisions: (number | undefined)[] = [];
  /** What each of those decisions carried for V7 (lit, confirm id), in the same order. */
  readonly decidedSpoken: (CapsuleSpoken | undefined)[] = [];
  /** Set to refuse the next decision with this error. */
  decideRefusal: Error | undefined;
  /** While set, a decision's answer waits for it. */
  decideWait: Promise<void> | undefined;
  private readonly cardListeners = new Set<(card: ApprovalCard) => void>();
  /** Every card the engine sent, as it last stood. */
  private readonly cards = new Map<string, ApprovalCard>();
  /** Cards already waiting before the press, read for "what needs me?". */
  readonly standing = new Map<string, ApprovalCard>();
  card = async (id: string): Promise<ApprovalCard | null> => this.standing.get(id) ?? null;

  /** The words each in-window press asked to be read. */
  readonly appActs: string[] = [];
  /** The yes word of the card each was read against, in the same order. */
  readonly appActYes: (string | undefined)[] = [];
  /** How the engine reads the next in-window words. */
  reading: ComposeAppActResult = {
    verb: "none",
    phrase_ids: [],
    words: null,
    amount: null,
    currency: null,
    book: null,
  };
  /** Set to refuse reading in-window words with this error. */
  readingRefusal: Error | undefined;

  /** What Settings › Model says Atlas runs on (model_key.get). */
  modelUse: Pick<ModelKeyView, "use" | "plan"> = { use: "atlas-key", plan: "atlas-key" };
  modelKey = async (): Promise<Pick<ModelKeyView, "use" | "plan">> => this.modelUse;

  appAct = async (words: string, yesWord?: string): Promise<ComposeAppActResult> => {
    this.appActs.push(words);
    this.appActYes.push(yesWord);
    if (this.readingRefusal) throw this.readingRefusal;
    return this.reading;
  };
  submit = async (instruction: string, screen: ComposeScreen): Promise<string> => {
    this.presses.push({ instruction, screen });
    if (this.refusal) throw this.refusal;
    return this.sessionId;
  };
  interrupt = (sessionId: string): void => {
    this.interrupted.push(sessionId);
  };
  onEvent = (listener: (event: SessionEvent) => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };
  decide = async (
    card: string,
    decision: ApprovalDecision,
    by: DecisionBy,
    expectedRevision?: number,
    spoken?: CapsuleSpoken,
  ): Promise<ApprovalCard> => {
    this.decisions.push({ card, decision, by });
    this.decidedRevisions.push(expectedRevision);
    this.decidedSpoken.push(spoken);
    await this.decideWait;
    const refusal = this.decideRefusal;
    this.decideRefusal = undefined;
    if (refusal) throw refusal;
    // Not now leaves it waiting, set aside until the morning, as the engine answers.
    if (decision === "not_now") return { ...this.known(card), set_aside_until: SET_ASIDE_UNTIL };
    return { ...this.known(card), status: decision === "approve" ? "sending" : "dismissed" };
  };
  /** Each change in words said to a card, in order. */
  readonly revisions: { card: string; words: string }[] = [];
  /** How the engine rewrites the next card changed in words (always `edited`). */
  rewrite: Partial<ApprovalCard> = {};
  /** While set, a change in words waits for it. */
  reviseWait: Promise<void> | undefined;
  /** Set to refuse the next change in words with this error. */
  reviseRefusal: Error | undefined;
  /** Each figure the rep gave a card, in order. */
  readonly figures: ({ card: string } & Omit<ApprovalValueParams, "approval_id">)[] = [];
  /** Set to refuse the next figure with this error. */
  valueRefusal: Error | undefined;

  revise = async (card: string, words: string): Promise<ApprovalCard> => {
    this.revisions.push({ card, words });
    await this.reviseWait;
    const refusal = this.reviseRefusal;
    this.reviseRefusal = undefined;
    if (refusal) throw refusal;
    const rewritten = { ...this.known(card), edited: true, ...this.rewrite };
    this.cards.set(card, rewritten);
    return rewritten;
  };
  value = async (
    card: string,
    figure: Omit<ApprovalValueParams, "approval_id">,
  ): Promise<ApprovalCard> => {
    this.figures.push({ card, ...figure });
    const refusal = this.valueRefusal;
    this.valueRefusal = undefined;
    if (refusal) throw refusal;
    return this.known(card);
  };
  onCardChange = (listener: (card: ApprovalCard) => void): (() => void) => {
    this.cardListeners.add(listener);
    return () => this.cardListeners.delete(listener);
  };
  private readonly reachListeners = new Set<(open: boolean) => void>();
  onReach = (listener: (open: boolean) => void): (() => void) => {
    this.reachListeners.add(listener);
    return () => this.reachListeners.delete(listener);
  };
  /** Main's connection to the engine opens (true) or stops being open (false). */
  reach(open: boolean): void {
    for (const listener of [...this.reachListeners]) listener(open);
  }
  onLost = (listener: () => void): (() => void) => {
    this.lostListeners.add(listener);
    return () => this.lostListeners.delete(listener);
  };

  private known(card: string): ApprovalCard {
    const known = this.cards.get(card);
    if (!known) throw new Error(`no card ${card}`);
    return known;
  }

  /** The connection to the engine drops. */
  lose(): void {
    for (const listener of [...this.lostListeners]) listener();
  }

  /** The engine sends one of the run's events. */
  send<T extends EventType>(type: T, payload: EventPayloads[T], sessionId = this.sessionId) {
    const event = { type, session_id: sessionId, seq: ++this.seq, payload } as SessionEvent;
    if (event.type === "approval.request" || event.type === "approval.update")
      this.cards.set(event.payload.card.id, event.payload.card);
    for (const listener of [...this.listeners]) listener(event);
    if (event.type === "approval.update")
      for (const listener of [...this.cardListeners]) listener(event.payload.card);
  }

  /** The run ends complete with `text`; `acted` when a step carried out what the rep asked,
   * `checked_in` when it ended in a Check-in. */
  answer(
    text: string,
    status: "complete" | "error" | "interrupted" | "yielded" = "complete",
    {
      acted = false,
      checked_in = false,
      reason,
      error = "Atlas's model had a problem on its side.",
    }: { acted?: boolean; checked_in?: boolean; reason?: RunFailure; error?: string } = {},
  ) {
    this.send("message.complete", {
      status,
      text,
      acted,
      checked_in,
      error: status === "error" ? error : null,
      ...(reason && { reason }),
      usage: {
        input_tokens: 0,
        cached_tokens: 0,
        cache_write_tokens: 0,
        output_tokens: 0,
        reasoning_tokens: 0,
        cost_usd: 0,
      },
    });
  }

  get listening(): number {
    return this.listeners.size;
  }

  /** How many listeners hear cards change, whichever session's. */
  get cardListening(): number {
    return this.cardListeners.size;
  }
}

/** Atlas's own window as a press reaches it: whether it is in front, whether its screen takes the
 * key (`takes`: no takeover showing), the words handed to it and dropped, and how it answers. By
 * default it takes the words at once and answers `answer`; `silent` never takes them (still
 * loading, hung), `holding` takes them and answers only when the test says (`answerNow`). */
export class FakeAtlasWindow implements AtlasWindowPort {
  front = false;
  takes = true;
  answer: HeardOutcome = { kind: "unhandled" };
  /** What it answers words handed back confirmed (the user sent what it held for review). */
  confirmedAnswer: HeardOutcome = { kind: "sent", to: "chat" };
  /** Whether each hand-over was the user's confirmed words, in order. */
  readonly confirmed: boolean[] = [];
  silent = false;
  holding = false;
  /** The words handed to the window, in order. */
  readonly handed: string[] = [];
  /** The words the window was told to drop, in order. */
  readonly dropped: string[] = [];
  /** What the window was told of the key, down (true) or up (false), in order (P12). */
  readonly pressings: boolean[] = [];
  pressing = (down: boolean): void => {
    this.pressings.push(down);
  };
  /** What the window was told of the capsule holding the words, in order (P-R199 c). */
  readonly holds: boolean[] = [];
  capsuleHolds = (on: boolean): void => {
    this.holds.push(on);
  };
  private held: ((outcome: HeardOutcome) => void) | null = null;

  inFront = (): boolean => this.front;
  takesKey = (): boolean => this.takes;
  hand = (words: string, _within?: number, confirmed = false): HandOver => {
    this.handed.push(words);
    this.confirmed.push(confirmed);
    const answer = confirmed ? this.confirmedAnswer : this.answer;
    let take: () => void = () => undefined;
    let settle: (outcome: HeardOutcome) => void = () => undefined;
    const taken = new Promise<void>((resolve) => (take = resolve));
    const outcome = new Promise<HeardOutcome>((resolve) => (settle = resolve));
    if (!this.silent) {
      take();
      if (this.holding) this.held = settle;
      else settle(answer);
    }
    return { taken, outcome, drop: () => this.dropped.push(words) };
  };

  /** The window answers the words it holds. */
  answerNow(outcome: HeardOutcome): void {
    this.held?.(outcome);
    this.held = null;
  }
}

/** `teach`: the gesture is taught where it happens (P11), as on a computer that has never pressed.
 * `sends`: "at once" (the default), the user sends what a press heard as soon as the capsule
 * shows it for review, so a test sees what the words do once sent; "by hand", the test sends it
 * (`controller.sendPressed()`) or drops it. */
export function composeHarness({
  teach = false,
  accessibility = true,
  platform = "darwin",
  sends = "at once",
}: {
  teach?: boolean;
  accessibility?: boolean;
  platform?: NodeJS.Platform;
  sends?: "at once" | "by hand";
} = {}) {
  /** Each System Settings page a look row's key opened (P18). */
  const settingsOpened: string[] = [];
  let connectorsOpened = 0;
  const helper = new FakeComposeHelper();
  const capsule = new FakeComposeCapsule();
  const voice = new FakeVoice();
  const engine = new FakeComposeEngine();
  const clipboard = new FakeClipboard();
  const escape = new FakeEscape();
  const tab = new FakeEscape();
  const door = new FakeEscape();
  /** Each session the door opened in Atlas's window (P47). */
  const sessionsOpened: string[] = [];
  /** Each window the ring was drawn around. */
  const rings: Bounds[] = [];
  let refusal: Refusal | null = null;
  let gestureResets = 0;
  let needs: NeedsSummary = NO_NEEDS;
  const atlasWindow = new FakeAtlasWindow();
  /** Each card the rep asked to see in Approvals. */
  const openedApprovals: string[] = [];
  /** Each timing the press reported for its run's Trace: its kind, session and short word. */
  const beats: [string, string | null, string][] = [];
  const controller = new ComposeController({
    helper,
    capsule,
    openVoice: voice.open,
    engine,
    clipboard,
    escape,
    tab,
    door,
    openSession: (session: string) => sessionsOpened.push(session),
    ring: { show: (bounds: Bounds) => rings.push(bounds) },
    refusal: () => refusal,
    resetGesture: () => {
      gestureResets += 1;
    },
    newPressId: () => "press-1",
    pasteKey: "⌘V",
    atlasWindow,
    openApprovals: (card: string) => openedApprovals.push(card),
    beat: (kind, sessionId, detail = "") => {
      beats.push([kind, sessionId, detail]);
    },
    needsNow: () => needs,
    accessibilityOn: async () => accessibility,
    platform,
    openSettings: (page) => settingsOpened.push(page),
    openConnectors: () => {
      connectorsOpened += 1;
    },
    ...(teach && {
      teach: {
        taught: () => 0,
        count: () => undefined,
        key: () => ({ how: "Hold" as const, caps: ["⌥", "Space"] }),
      },
      askMore: { taught: () => 0, count: () => undefined },
    }),
  });
  capsule.onCloseMic = (takeId) => controller.micEvent({ takeId, kind: "closed", drained: true });
  if (sends === "at once")
    capsule.onShow = (view) => {
      if (view.kind === "review") controller.sendPressed();
    };
  return {
    controller,
    settingsOpened,
    openedConnectors: () => connectorsOpened,
    helper,
    capsule,
    voice,
    engine,
    clipboard,
    escape,
    tab,
    door,
    sessionsOpened,
    rings,
    openedApprovals,
    beats,
    refuse: (sentence: string | null, act?: NoticeAct) => {
      refusal = sentence === null ? null : { text: sentence, ...(act && { act }) };
    },
    /** What the main window last said needs the user. */
    setNeeds: (summary: NeedsSummary) => {
      needs = summary;
    },
    gestureResets: () => gestureResets,
    atlasWindow,
    /** Whether Atlas's own window is in front from now on. */
    atlasInFront: (front: boolean) => {
      atlasWindow.front = front;
    },
  };
}

/** A card a Compose run drafted, waiting for the rep: an invite unless `changes` say otherwise. */
export function draftedCard(changes: Partial<ApprovalCard> = {}): ApprovalCard {
  return {
    id: "card-1",
    session_id: "compose-1",
    kind: "calendar.change",
    account: "rowan@example.com",
    summary: "Invite priya@acme.com: Thursday 3pm",
    status: "pending",
    edited: false,
    problem: null,
    link: null,
    email: null,
    calendar: null,
    request: null,
    slack: null,
    crm: null,
    note: null,
    text_message: null,
    browser: null,
    finance: null,
    purchase: null,
    spend: null,
    app_action: null,
    app_launch: null,
    campaign: null,
    proposed_at: 1_791_558_000,
    click_only: false,
    yes_word: "Book",
    place: "approvals",
    category: "answer",
    ...changes,
  };
}
