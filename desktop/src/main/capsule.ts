// The capsule listens near the pointer on Mac and docks at the foot of the display for decisions.
import { join } from "node:path";
import { app, BrowserWindow, screen, type WebContents } from "electron";
import type {
  CapsuleState,
  CapsuleView,
  CueKind,
  MicCommand,
  NoticeAct,
  SolidBox,
} from "../preload/bridge";
import {
  CAPSULE_FADE_MS,
  CLOSE_ALONE_MS,
  CLOSE_FAST_MS,
  CLOSE_WITH_SHEET_MS,
  DONE_CHECK_MS,
  DONE_MS,
} from "../shared/capsule-pace";
import {
  type Area,
  CAPSULE_LEAST_HEIGHT,
  CAPSULE_TOP_MARGIN,
  CAPSULE_WIDTH,
  capsuleBounds,
  hasSheet,
  listeningBounds,
  sheetRoom,
} from "../shared/capsule-place";
import { noticeWords } from "../shared/notice-words";
import { writingStatus } from "../shared/writing-words";

export { capsuleBounds };
import type { ComposeCapsule } from "./compose/controller";
import { recoverRenderer, recoveryOnThisComputer } from "./renderer-recovery";
import type { Event } from "../preload/edge";
import { capsuleEdge } from "../preload/edges/capsule";
import { tell, type Told } from "./answer";
import { loadAtlasPage } from "./app-page";
import { mayOpenDevTools } from "./developer";

type Telling = (contents: WebContents) => void;
const telling =
  <F>(channel: Event<F>, ...value: Told<F>): Telling =>
  (contents) =>
    tell(contents, channel, ...value);

const WIDTH = CAPSULE_WIDTH;
const LEAST_HEIGHT = CAPSULE_LEAST_HEIGHT;
const TOP_MARGIN = CAPSULE_TOP_MARGIN;
/** A frame and a little: a window just grown draws its view at the new size before it shows. */
const REDRAW_MS = 34;
/** A renderer that never says how tall it is (one still loading, or gone) is shown after this. */
const REVEAL_ANYWAY_MS = 1_000;

function noticeMs(text: string, act: boolean): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return Math.min(9_000, Math.max(act ? 6_000 : 2_600, words * 300));
}

/** The views that may open the capsule with no press: a call's offer to record, the two-hour "Still
 * in the meeting?", a recording's own view and the meeting's notices. Every other view opens it
 * only
 * inside a press the user started. */
export const UNPROMPTED_D1_EXEMPT: readonly CapsuleView["kind"][] = [
  "meeting-offer",
  "meeting-check-in",
];

/** A press's aftermath keeps its token this long once the press is over (a Tab's notice,
 * Dictate's clipboard line, the recovery sheet). */
export const PRESS_LINGER_MS = 10_000;

const pressable = (view: CapsuleView): boolean =>
  (view.kind === "notice" && view.act !== undefined) ||
  (view.kind === "writing" && (hasSheet(view) || view.stage === "undo")) ||
  (view.kind === "listening" && (view.canPoint === true || Boolean(view.pointed)) && !view.bead) ||
  view.kind === "point-ask" ||
  view.kind === "answer" ||
  view.kind === "questions" ||
  view.kind === "meeting-offer" ||
  view.kind === "meeting-check-in" ||
  view.kind === "screen-control";

/**
 * How a parked capsule leaves the screen: transparent on a Mac and Windows, as ordering a panel out
 * and back in loses its all-Spaces behaviour on macOS 26; hidden on Linux, where a desktop with no
 * compositor draws a transparent window black. */
const parksBy = (platform: string): "transparent" | "hidden" =>
  platform === "linux" ? "hidden" : "transparent";

/**
 * Created once and never closed: between takes it is parked (`parksBy`) and click-through. Its
 * renderer also owns the microphone. The window is made by `open`, once the main window has shown,
 * or by whatever first needs it; what main sends before its renderer says it listens
 * (`rendererReady`) waits, in order.
 */
export class CapsuleWindow implements ComposeCapsule {
  onMeetingDisplaced: (() => void) | null = null;
  /** Told when the renderer died, before its replacement loads: a take it was hearing is over. */
  onRendererGone: (() => void) | null = null;
  get idle(): boolean {
    return (
      this.view.kind === "hidden" ||
      this.view.kind === "meeting-check-in" ||
      this.view.kind === "screen-control"
    );
  }
  private made: BrowserWindow | null = null;
  private listening = false;
  private waiting: Telling[] = [];
  private noticeTimer: ReturnType<typeof setTimeout> | undefined;
  private parkTimer: ReturnType<typeof setTimeout> | undefined;
  private revealTimer: ReturnType<typeof setTimeout> | undefined;
  private revealing = false;
  private view: CapsuleView = { kind: "hidden" };
  private readonly micListeners = new Set<(open: boolean) => void>();
  private resting: CapsuleView | null = null;
  private behindControl: CapsuleView | null = null;
  private height = LEAST_HEIGHT;
  private solid: SolidBox[] = [];
  private overGlass = true;
  private pressing = false;
  private pressWindow: Area | null = null;
  private atPointer = false;
  private pressPoint: { x: number; y: number } | null = null;
  private anchor: { x: number; y: number } | null = null;
  private sounds = true;
  private inRecordings = false;
  private lingerUntil = 0;
  private marks: {
    pressed: number;
    fromKey: boolean;
    sent: number | null;
    painted: number | null;
  } | null = null;

  /** `marks`: keep each bead's key-to-paint timings (a verify run's only); `announce`: speaks for a
   * screen reader, as this window never takes focus and its live region goes unheard. */
  constructor(
    private readonly options: {
      marks?: boolean;
      announce?: (words: string) => void;
      platform?: string;
    } = {},
  ) {}

  announce(words: string): void {
    this.options.announce?.(words);
  }

  private get platform(): string {
    return this.options.platform ?? process.platform;
  }

  /** A press the user started (the key, the menu bar's item, a verify call): the capsule may open
   * until it is over. */
  pressOpen(source?: "compose"): void {
    if (source !== "compose") this.anchor = null;
    else if (this.view.kind === "hidden") this.anchor = screen.getCursorScreenPoint();
    this.pressing = true;
    this.pressWindow = null;
    this.atPointer = false;
    this.pressPoint =
      this.platform === "darwin" && !hasSheet(this.view)
        ? (this.anchor ?? screen.getCursorScreenPoint())
        : null;
  }

  private get listeningPoint() {
    const view = this.view;
    return view.kind === "listening" && view.mode && !view.teach && !view.under && !view.pointed
      ? this.pressPoint
      : null;
  }

  // Keep the listening bead by the cursor, then move the reply clear of the chat text.
  dockReply(): void {
    this.anchor = null;
  }

  /** The window the user works in for this press: a capsule this press opened under the pointer
   * moves to its display, and one it opens later opens there. A view that stood before the press
   * stays where it is. */
  frontWindow(window: Area): void {
    this.pressWindow = window;
    if (this.atPointer && this.view.kind !== "hidden") this.place(false);
  }

  /** The press is over: its token lingers PRESS_LINGER_MS for its aftermath. */
  pressOver(): void {
    if (!this.pressing) return;
    this.pressing = false;
    this.pressPoint = null;
    this.anchor = null;
    this.pressWindow = null;
    this.lingerUntil = Date.now() + PRESS_LINGER_MS;
    this.settle();
  }

  private get prompted(): boolean {
    return this.pressing || Date.now() < this.lingerUntil;
  }

  /** A press went down: its bead's timings start at `at`, when the key went down on main's clock,
   * else now. */
  pressed(at?: number): void {
    if (this.options.marks)
      this.marks = {
        pressed: at ?? performance.now(),
        fromKey: at !== undefined,
        sent: null,
        painted: null,
      };
  }

  private answerMarks: { sent: number; painted: number | null } | null = null;

  /** The renderer drew the bead's first frame, or the first frame the whole answer was on the
   * sheet. */
  painted(view: "bead" | "answer" = "bead"): void {
    if (view === "answer") {
      if (this.answerMarks && this.answerMarks.painted === null)
        this.answerMarks.painted = performance.now();
      return;
    }
    if (this.marks && this.marks.painted === null) this.marks.painted = performance.now();
  }

  /** Makes the window and loads its renderer, if not yet made. */
  open(): BrowserWindow {
    if (this.made) return this.made;
    const window = new BrowserWindow({
      width: WIDTH,
      height: LEAST_HEIGHT,
      show: false,
      frame: false,
      transparent: true,
      resizable: false,
      movable: false,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      focusable: false,
      skipTaskbar: true,
      hasShadow: false,
      acceptFirstMouse: true,
      type: this.platform === "darwin" ? "panel" : "toolbar",
      webPreferences: {
        preload: join(__dirname, "../preload/index.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        devTools: mayOpenDevTools(),
        // The mic and its worklet keep running while the capsule is parked.
        backgroundThrottling: false,
      },
    });
    this.made = window;
    this.waiting.unshift(telling(capsuleEdge.part.onSounds, this.sounds));
    window.setAlwaysOnTop(true, "screen-saver");
    window.setVisibleOnAllWorkspaces(true, {
      visibleOnFullScreen: true,
      skipTransformProcessType: true,
    });
    this.mouse();
    window.setContentProtection(!this.inRecordings);
    if (this.view.kind === "hidden") this.park();
    window.webContents.on("did-start-loading", () => {
      this.listening = false;
    });
    recoverRenderer(window.webContents, {
      ...recoveryOnThisComputer("the capsule", "Dictate and Compose keep stopping unexpectedly."),
      gone: () => this.rendererGone(),
    });
    void loadAtlasPage(window, "capsule");
    if (parksBy(this.platform) === "transparent")
      window.once("ready-to-show", () => window.showInactive());
    return window;
  }

  /** The renderer listens now: what waited goes to it, in order. */
  rendererReady(): void {
    this.listening = true;
    const waiting = this.waiting;
    this.waiting = [];
    for (const told of waiting) told(this.open().webContents);
  }

  private rendererGone(): void {
    this.listening = false;
    this.waiting = [
      telling(capsuleEdge.part.onSounds, this.sounds),
      telling(capsuleEdge.part.onView, this.view),
    ];
    this.onRendererGone?.();
  }

  owns(sender: WebContents): boolean {
    return sender === this.made?.webContents;
  }

  /** Keep `view` to come back to whenever what shows ends, shown now if nothing else is; null
   * lets the capsule close again (the recording ended). */
  rest(view: CapsuleView | null): void {
    const was = this.resting;
    this.resting = view;
    if (this.controlling) return;
    if (view && this.idle) this.show(view, "meeting");
    else if (!view && was && this.view === was) this.show({ kind: "hidden" });
  }

  /** Hears each view as it shows. */
  onShown: ((view: CapsuleView) => void) | undefined;
  /** Hears when nothing needs the capsule any more: no press, no control, no card. */
  onFree: (() => void) | undefined;

  private settle(): void {
    queueMicrotask(() => {
      const idle = this.view.kind === "hidden" || this.view === this.resting;
      if (idle && !this.pressing && !this.controlling) this.onFree?.();
    });
  }

  private controlling = false;

  /** A meeting ending must not clear the control session's Stop button. */
  control(view: CapsuleView | null): void {
    if (view?.kind === "screen-control") {
      if (!this.controlling && (this.view.kind === "writing" || this.pressing))
        this.behindControl = this.view.kind === "hidden" ? null : this.view;
      this.controlling = true;
      this.show(view, "meeting");
    } else if (this.controlling) {
      this.controlling = false;
      const waiting = this.behindControl;
      this.behindControl = null;
      // A writing card outlives its press: it may hold the only copy of what the user said.
      if (waiting?.kind === "writing") this.show(waiting, "meeting");
      else if (waiting && this.pressing) this.show(waiting);
      else this.show(this.resting ?? { kind: "hidden" }, "meeting");
      this.settle();
    }
  }

  /** Show `view`. Hiding what was showing plays the capsule's exit and parks the window once it is
   * over; a view shown meanwhile keeps it up. Hiding while a view rests shows that view instead. */
  show(next: CapsuleView, from: "press" | "meeting" = "press"): void {
    // The physical Stop button stays reachable even while a press streams its answer.
    if (this.controlling && next.kind !== "screen-control") {
      // A meeting's notice isn't worth the words a writing card holds.
      if (from === "meeting" && this.behindControl?.kind === "writing") return;
      this.behindControl =
        (this.pressing || next.kind === "writing") && next.kind !== "hidden" ? next : null;
      return;
    }
    const view = next.kind === "hidden" && this.resting ? this.resting : next;
    if (
      this.view.kind === "hidden" &&
      view.kind !== "hidden" &&
      !this.prompted &&
      !(
        from === "meeting" &&
        ((view.kind === "screen-control" && this.controlling) ||
          UNPROMPTED_D1_EXEMPT.includes(view.kind) ||
          view.kind === "notice" ||
          // The user's own words, coming back once the capsule is free.
          view.kind === "writing" ||
          view === this.resting)
      )
    ) {
      if (!app.isPackaged) console.info(`capsule: unprompted ${view.kind} dropped`);
      return;
    }
    if (this.view.kind === "meeting-offer" && view.kind !== "meeting-offer")
      this.onMeetingDisplaced?.();
    clearTimeout(this.noticeTimer);
    clearTimeout(this.parkTimer);
    clearTimeout(this.revealTimer);
    const was = this.view;
    const wasShown = was.kind !== "hidden";
    const wasAnchored = this.listeningPoint !== null;
    if (from === "meeting" || view === this.resting || view.kind === "hidden") this.anchor = null;
    this.view = view;
    this.onShown?.(view);
    this.settle();
    if (view.kind !== "listening") this.pressPoint = null;
    if (wasAnchored && view.kind !== "listening") this.anchor = null;
    // A pointer on another display must not take the decision away from the captured app.
    const stay = wasShown && !(wasAnchored && !this.listeningPoint && this.pressWindow);
    if (!wasShown) this.overGlass = true;
    this.syncFocusable(view.kind === "point-ask");
    this.mouse();
    if (view.kind === "hidden") {
      this.revealing = false;
      const closing = view.closing ?? true;
      this.send(capsuleEdge.part.onView, wasShown ? { kind: "hidden", closing } : view);
      if (!wasShown) this.park();
      else
        this.parkTimer = setTimeout(
          () => this.park(),
          !closing
            ? CAPSULE_FADE_MS + 40
            : closing === "fast"
              ? CLOSE_FAST_MS
              : hasSheet(was)
                ? CLOSE_WITH_SHEET_MS
                : CLOSE_ALONE_MS,
        );
      return;
    }
    this.send(capsuleEdge.part.onView, this.withRoom(view, stay));
    if (view.kind === "notice") this.announce(noticeWords(view));
    if (view.kind === "writing" && view.stage !== "working") {
      const key =
        view.stage === "review" ? ` Press Tab to ${view.replace ? "replace" : "insert"}.` : "";
      this.announce(writingStatus(view) + key);
    }
    if (view.kind === "listening" && view.bead && this.marks && this.marks.sent === null)
      this.marks.sent = performance.now();
    if (
      view.kind === "answer" &&
      !view.streaming &&
      this.options.marks &&
      (!wasShown || was.kind !== "answer" || was.streaming)
    )
      this.answerMarks = { sent: performance.now(), painted: null };
    this.place(stay);
    // A view out of nothing waits, transparent, to be drawn at its size: macOS stretches what a
    // growing
    // window holds.
    if (wasShown && !this.revealing) this.appear();
    else {
      this.revealing = true;
      this.revealTimer = setTimeout(() => this.reveal(), REVEAL_ANYWAY_MS);
    }
    if (view.kind === "notice")
      this.noticeTimer = setTimeout(
        () => this.show({ kind: "hidden" }),
        noticeMs(view.text, view.act !== undefined),
      );
    if (view.kind === "done")
      this.noticeTimer = setTimeout(
        () => this.show({ kind: "hidden" }),
        view.words ? DONE_MS : DONE_CHECK_MS,
      );
  }

  /**
   * The notice's key was pressed: what it does, once; the capsule goes. Null when what shows has no
   * key. */
  takeNoticeAct(): NoticeAct | null {
    const view = this.view;
    if (view.kind !== "notice" || !view.act) return null;
    this.show({ kind: "hidden", closing: "fast" });
    return view.act;
  }

  private withRoom(view: CapsuleView, stay: boolean): CapsuleView {
    if (
      view.kind !== "answer" &&
      view.kind !== "questions" &&
      view.kind !== "writing" &&
      view.kind !== "point-ask" &&
      view.kind !== "listening"
    )
      return view;
    return { ...view, ...sheetRoom(this.area(stay)) };
  }

  private area(stay: boolean): Area {
    const point = this.listeningPoint;
    if (point) return screen.getDisplayNearestPoint(point).workArea;
    if (stay && this.made) {
      const { x, y } = this.made.getBounds();
      return screen.getDisplayNearestPoint({ x, y }).workArea;
    }
    if (this.pressWindow) return screen.getDisplayMatching(this.pressWindow).workArea;
    return screen.getDisplayNearestPoint(this.anchor ?? screen.getCursorScreenPoint()).workArea;
  }

  glass(over: boolean): void {
    this.overGlass = over;
    this.mouse();
  }

  // The app behind gets the mouse over the empty glass, its moves still forwarded (macOS and
  // Windows). On Linux Electron does not support `{ forward: true }`, so pressable views accept
  // mouse events directly instead of turning click-through.
  private mouse(): void {
    const window = this.open();
    const mode = capsuleMouseMode(this.view, this.overGlass, this.platform);
    if (mode === "ignore") window.setIgnoreMouseEvents(true);
    else if (mode === "forward") window.setIgnoreMouseEvents(true, { forward: true });
    else window.setIgnoreMouseEvents(false);
  }

  /** The renderer measured what it shows: the window grows or shrinks to it, its foot staying
   * where it is. `solid`: the sheet's and the bar's boxes, for `contains`. */
  fitHeight(height: number, solid?: SolidBox[]): void {
    if (solid) this.solid = solid;
    const next = Math.max(LEAST_HEIGHT, Math.round(height));
    const grown = next !== this.height;
    this.height = next;
    if (grown && this.view.kind !== "hidden") this.place(true);
    if (!this.revealing) return;
    clearTimeout(this.revealTimer);
    if (grown) this.revealTimer = setTimeout(() => this.reveal(), REDRAW_MS);
    else this.reveal();
  }

  private reveal(): void {
    clearTimeout(this.revealTimer);
    if (!this.revealing) return;
    this.revealing = false;
    if (this.view.kind !== "hidden") this.appear();
  }

  /** The window as it stands, for a verify run's `capsule state`: read only. */
  inspect(): CapsuleState {
    const window = this.open();
    const bounds = window.getBounds();
    const { workArea } = screen.getDisplayMatching(bounds);
    return {
      bounds,
      opacity: window.getOpacity(),
      view: this.view.kind,
      display: { x: workArea.x, y: workArea.y, width: workArea.width, height: workArea.height },
      press:
        this.marks && this.marks.sent !== null
          ? {
              sentAfterPressMs: round(this.marks.sent - this.marks.pressed),
              paintedAfterSentMs:
                this.marks.painted === null ? null : round(this.marks.painted - this.marks.sent),
              fromKey: this.marks.fromKey,
            }
          : null,
      ...(this.options.marks && {
        answer: this.answerMarks
          ? {
              paintedAfterSentMs:
                this.answerMarks.painted === null
                  ? null
                  : round(this.answerMarks.painted - this.answerMarks.sent),
            }
          : null,
      }),
    };
  }

  /** Whether a point on screen falls on what the capsule draws (the sheet, the bar), not merely
   * inside its window; a renderer that has reported no boxes yet is measured by the window. */
  contains(x: number, y: number): boolean {
    if (this.view.kind === "hidden" || !this.made) return false;
    const { x: left, y: top, width, height } = this.made.getBounds();
    const inside = (box: SolidBox) =>
      x >= box.x && x < box.x + box.width && y >= box.y && y < box.y + box.height;
    if (this.solid.length === 0) return inside({ x: left, y: top, width, height });
    return this.solid.some((box) => inside({ ...box, x: left + box.x, y: top + box.y }));
  }

  /** Whether the user's Sounds switch is on: when off, no start tone plays to echo back. */
  get soundsOn(): boolean {
    return this.sounds;
  }

  /** The user's Sounds switch: the capsule plays its tones only while it is on. */
  setSounds(on: boolean): void {
    this.sounds = on;
    if (this.made) this.send(capsuleEdge.part.onSounds, on);
  }

  /** The user's Show the capsule in recordings switch: recordings and screen shares see the capsule
   * only while it is on
   * (docs/adr/2026-10-14-the-capsule-is-a-system-wide-panel-hidden-from-recordings-light-only.md).
   * */
  setInRecordings(on: boolean): void {
    this.inRecordings = on;
    this.made?.setContentProtection(!on);
  }

  cue(kind: CueKind): void {
    this.send(capsuleEdge.part.onCue, kind);
  }

  openMic(takeId: string): void {
    this.mic({ kind: "open", takeId });
    for (const listener of this.micListeners) listener(true);
  }

  closeMic(takeId: string): void {
    this.mic({ kind: "close", takeId });
    for (const listener of this.micListeners) listener(false);
  }

  dropMic(takeId: string): void {
    this.mic({ kind: "drop", takeId });
    for (const listener of this.micListeners) listener(false);
  }

  /** Hears each open and close of the mic for a key's take; returns the unsubscribe. */
  onMic(listener: (open: boolean) => void): () => void {
    this.micListeners.add(listener);
    return () => this.micListeners.delete(listener);
  }

  private mic(command: MicCommand): void {
    this.send(capsuleEdge.part.onMic, command);
  }

  private send<F>(channel: Event<F>, ...value: Told<F>): void {
    const window = this.open();
    const told = telling(channel, ...value);
    if (this.listening) told(window.webContents);
    else this.waiting.push(told);
  }

  private syncFocusable(on: boolean): void {
    const window = this.made;
    if (!window) return;
    const maybe = window as BrowserWindow & { setFocusable?: (focusable: boolean) => void };
    maybe.setFocusable?.(on);
  }

  private appear(): void {
    const window = this.open();
    if (parksBy(this.platform) === "hidden" && !window.isVisible()) window.showInactive();
    window.setOpacity(1);
    if (this.view.kind === "point-ask") {
      const maybe = window as BrowserWindow & { focus?: () => void };
      maybe.focus?.();
    }
  }

  private park(): void {
    const window = this.open();
    window.setOpacity(0);
    if (parksBy(this.platform) === "hidden") window.hide();
    this.height = LEAST_HEIGHT;
  }

  private place(stay: boolean): void {
    const window = this.open();
    const area = this.area(stay);
    const point = this.listeningPoint;
    if (point) {
      this.atPointer = false;
      window.setBounds(listeningBounds(area, point));
      return;
    }
    if (!stay) this.atPointer = this.pressWindow === null;
    window.setBounds(
      capsuleBounds({
        area,
        height: this.height,
        width: WIDTH,
        topMargin: TOP_MARGIN,
        pointer: this.anchor,
      }),
    );
  }
}

const round = (ms: number): number => Math.round(ms * 10) / 10;

export type CapsuleMouseMode = "ignore" | "forward" | "accept";

/** Mouse-event policy for the capsule window. Electron only supports `{ forward: true }` on macOS
 * and Windows, so on Linux pressable views accept clicks directly rather than turning
 * click-through. */
export function capsuleMouseMode(
  view: CapsuleView,
  overGlass: boolean,
  platform: string = process.platform,
): CapsuleMouseMode {
  if (!pressable(view)) return "ignore";
  if (overGlass && platform !== "linux") return "forward";
  return "accept";
}
