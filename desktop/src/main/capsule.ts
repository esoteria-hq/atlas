// The capsule window: at the bottom-centre of the screen, as tall as what its renderer shows (the
// capsule, and Compose's sheet above it); it never takes focus.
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
  sheetRoom,
} from "../shared/capsule-place";
import { noticeWords } from "../shared/notice-words";

/** Where the window stands on a work area (pure; the capsule lab places its frame by it). */
export { capsuleBounds };
import type { ComposeCapsule } from "./compose/controller";
import { recoverRenderer, recoveryOnThisComputer } from "./renderer-recovery";
import type { Event } from "../preload/edge";
import { capsuleEdge } from "../preload/edges/capsule";
import { tell, type Told } from "./answer";

/** One thing to tell the capsule's renderer, its value taken when it was said. */
type Telling = (contents: WebContents) => void;
const telling =
  <F>(channel: Event<F>, ...value: Told<F>): Telling =>
  (contents) =>
    tell(contents, channel, ...value);

/** The window's width: the widest sheet (480px) with room for its shadow and light (P7). */
const WIDTH = CAPSULE_WIDTH;
/** The capsule alone (36px) with the room for its light (40px over) and shadow (38px under); the
 * renderer's reports never go below it. */
const LEAST_HEIGHT = CAPSULE_LEAST_HEIGHT;
/** How near an answer's window may come to the top of the screen (old Atlas ANSWER_TOP_MARGIN). */
const TOP_MARGIN = CAPSULE_TOP_MARGIN;
/** A frame and a little: a window just grown draws its view at the new size before it shows. */
const REDRAW_MS = 34;
/** A renderer that never says how tall it is (one still loading, or gone) is shown after this. */
const REVEAL_ANYWAY_MS = 1_000;

/** A notice stays long enough to read (old Atlas ADR-1923): 300 ms a word, from 2.6 s to 9 s; one
 * with a key to press at least 6 s (P8). */
function noticeMs(text: string, act: boolean): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length;
  return Math.min(9_000, Math.max(act ? 6_000 : 2_600, words * 300));
}

/** The views that may open the capsule with no press (FIX-SPEC-PILL P13; meetings exempt): a
 * call's offer to record and the two-hour "Still in the meeting?". With them,
 * a recording's own view (`rest`) and the meeting controller's notices. Every other view opens the
 * capsule only inside a press the user started: the key, the menu bar's Talk to Atlas or
 * Dictate, or a verify run. */
export const UNPROMPTED_D1_EXEMPT: readonly CapsuleView["kind"][] = [
  "meeting-offer",
  "meeting-check-in",
];

/** A press's aftermath keeps its token this long once the press is over (a Tab's notice,
 * Dictate's clipboard line, the recovery sheet). */
export const PRESS_LINGER_MS = 10_000;

/** Views with keys to press: only these take clicks. */
const pressable = (view: CapsuleView): boolean =>
  (view.kind === "notice" && view.act !== undefined) ||
  view.kind === "answer" ||
  view.kind === "questions" ||
  view.kind === "review" ||
  view.kind === "meeting-offer" ||
  view.kind === "meeting-check-in";

/** Views with a sheet over the capsule, whose exit the capsule waits for. */
const withSheet = (view: CapsuleView): boolean =>
  view.kind === "meeting-offer" ||
  view.kind === "answer" ||
  view.kind === "questions" ||
  view.kind === "review" ||
  (view.kind === "listening" && Boolean(view.under));

/** How a parked capsule leaves the screen. On a Mac and Windows it stays shown, fully transparent:
 * ordering a panel out and back in loses its all-Spaces behaviour on macOS 26 (old Atlas ADR-589,
 * lessons L27). On Linux it hides, as a desktop with no compositor draws a transparent window
 * black (a 600x114 box mid-screen from launch, live 2026-12-03). */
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
    return this.view.kind === "hidden" || this.view.kind === "meeting-check-in";
  }
  private made: BrowserWindow | null = null;
  private listening = false;
  private waiting: Telling[] = [];
  private noticeTimer: ReturnType<typeof setTimeout> | undefined;
  private parkTimer: ReturnType<typeof setTimeout> | undefined;
  private revealTimer: ReturnType<typeof setTimeout> | undefined;
  /** Shown but still transparent: waiting for the renderer to draw it at its size. */
  private revealing = false;
  private view: CapsuleView = { kind: "hidden" };
  /** Who hears the mic opening and closing for Dictate or Talk to Atlas (a recording, to leave
   * what the rep said to Atlas out of the meeting). */
  private readonly micListeners = new Set<(open: boolean) => void>();
  /** What the capsule comes back to when whatever shows ends: a live recording's view, so a
   * Dictate press or a notice over it never leaves the rep without its Stop. */
  private resting: CapsuleView | null = null;
  private height = LEAST_HEIGHT;
  /** What the page draws (the sheet, the bar) in the window's own pixels, last reported (P-R206). */
  private solid: SolidBox[] = [];
  /** The pointer is on the window's empty glass, where clicks pass through to the app behind. */
  private overGlass = true;
  /** A press the user started is going (P13): the capsule may open. */
  private pressing = false;
  /** The window the user works in for this press, as the helper said (V15): a capsule the press
   * opens goes to its display; null until it says, and then the pointer's display. */
  private pressWindow: Area | null = null;
  /** This press opened the capsule under the pointer before its window was known. */
  private atPointer = false;
  /** The user's Sounds switch, told again to a renderer that replaces a dead one. */
  private sounds = true;
  /** The user's Show the capsule in recordings switch (D4): off, the window hides from them. */
  private inRecordings = false;
  /** Once a press is over, its aftermath may still open the capsule until then (epoch ms). */
  private lingerUntil = 0;
  /** The last bead's marks in main's clock (`marks` on): its press, its view's send, its paint;
   * `fromKey`, the press is when the key went down, as the helper said, not when main heard it. */
  private marks: {
    pressed: number;
    fromKey: boolean;
    sent: number | null;
    painted: number | null;
  } | null = null;

  /** `marks`: keep each bead's key-to-paint timings for `inspect` (a verify run's only).
   * `announce`: says words for a screen reader while focus stays in the user's app, as this window
   * never takes focus and its live region goes unheard (`announcer`).
   * `platform`: the computer's, which decides how the capsule parks. */
  constructor(
    private readonly options: {
      marks?: boolean;
      announce?: (words: string) => void;
      platform?: string;
    } = {},
  ) {}

  /** Words a screen reader says while focus stays in the user's app. */
  announce(words: string): void {
    this.options.announce?.(words);
  }

  private get platform(): string {
    return this.options.platform ?? process.platform;
  }

  /** A press the user started (the key, the menu bar's item, a verify call): the capsule may open
   * until it is over (P13). */
  pressOpen(): void {
    this.pressing = true;
    this.pressWindow = null;
    this.atPointer = false;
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
    this.pressWindow = null;
    this.lingerUntil = Date.now() + PRESS_LINGER_MS;
  }

  /** Whether a press the user started owns the capsule now. */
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

  /** The last answer's marks (`marks` on): its view's send and the frame it was whole (P25). */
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
      // The sheet's keys work on the first click, though the capsule never takes focus.
      acceptFirstMouse: true,
      type: this.platform === "darwin" ? "panel" : "toolbar",
      webPreferences: {
        preload: join(__dirname, "../preload/index.js"),
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        // The mic and its worklet keep running while the capsule is parked.
        backgroundThrottling: false,
      },
    });
    this.made = window;
    // Its renderer hears the Sounds switch before anything it could play a tone for.
    this.waiting.unshift(telling(capsuleEdge.part.onSounds, this.sounds));
    window.setAlwaysOnTop(true, "screen-saver");
    window.setVisibleOnAllWorkspaces(true, {
      visibleOnFullScreen: true,
      skipTransformProcessType: true,
    });
    this.mouse();
    window.setContentProtection(!this.inRecordings);
    if (this.view.kind === "hidden") this.park();
    // A renderer that reloads listens again only once it says so.
    window.webContents.on("did-start-loading", () => {
      this.listening = false;
    });
    // A renderer that died is reloaded in the same window, never a new one (ADR-589 above).
    recoverRenderer(window.webContents, {
      ...recoveryOnThisComputer("the capsule", "Dictate and Compose keep stopping unexpectedly."),
      gone: () => this.rendererGone(),
    });
    const devUrl = process.env["ELECTRON_RENDERER_URL"];
    if (devUrl) void window.loadURL(`${devUrl}#capsule`);
    else void window.loadFile(join(__dirname, "../renderer/index.html"), { hash: "capsule" });
    // Parked hidden, it shows only once a view is drawn (`appear`).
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

  /** The renderer died with whatever it was drawing and the mic: the one that replaces it is told
   * first what shows now, then whatever `onRendererGone` and the rest of main say meanwhile. */
  private rendererGone(): void {
    this.listening = false;
    this.waiting = [
      telling(capsuleEdge.part.onSounds, this.sounds),
      telling(capsuleEdge.part.onView, this.view),
    ];
    this.onRendererGone?.();
  }

  /** Whether an IPC message came from the capsule's renderer. */
  owns(sender: WebContents): boolean {
    return sender === this.made?.webContents;
  }

  /** Keep `view` to come back to whenever what shows ends, shown now if nothing else is; null
   * lets the capsule close again (the recording ended). */
  rest(view: CapsuleView | null): void {
    const was = this.resting;
    this.resting = view;
    if (view && this.idle) this.show(view, "meeting");
    else if (!view && was && this.view === was) this.show({ kind: "hidden" });
  }

  /** Show `view`. Hiding what was showing plays the capsule's exit (old Atlas's furl, mark and
   * fold) and parks the window once it is over; a view shown meanwhile keeps it up. Hiding while
   * a view rests shows that view instead. */
  show(next: CapsuleView, from: "press" | "meeting" = "press"): void {
    const view = next.kind === "hidden" && this.resting ? this.resting : next;
    // Only a press opens the capsule (P13): a view out of hidden with no token is dropped, but a
    // meeting's offer, check-in, rest view or notice (D1).
    if (
      this.view.kind === "hidden" &&
      view.kind !== "hidden" &&
      !this.prompted &&
      !(
        from === "meeting" &&
        (UNPROMPTED_D1_EXEMPT.includes(view.kind) ||
          view.kind === "notice" ||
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
    this.view = view;
    // Out of hidden the pointer is taken to be on glass; the page says when it is not, and says
    // again whenever what it draws changes under a still pointer.
    if (!wasShown) this.overGlass = true;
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
              : withSheet(was)
                ? CLOSE_WITH_SHEET_MS
                : CLOSE_ALONE_MS,
        );
      return;
    }
    this.send(capsuleEdge.part.onView, this.withRoom(view, wasShown));
    if (view.kind === "notice") this.announce(noticeWords(view));
    if (view.kind === "listening" && view.bead && this.marks && this.marks.sent === null)
      this.marks.sent = performance.now();
    if (view.kind === "answer" && this.options.marks && (!wasShown || was.kind !== "answer"))
      this.answerMarks = { sent: performance.now(), painted: null };
    // A view replacing another stays on the display it is on; a new one goes to the press's.
    this.place(wasShown);
    // A view out of nothing waits, transparent, for its renderer to say how tall it is and draw it
    // there: shown at once, the parked window showed for a frame, then a sheet's window grew and
    // macOS stretched what it held, a blur before the meeting offer (live 2026-10-22). A view
    // replacing one on screen shows at once, as its own animation carries the change.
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
    // The done beat holds a moment, longer with words to read, then leaves (P4).
    if (view.kind === "done")
      this.noticeTimer = setTimeout(
        () => this.show({ kind: "hidden" }),
        view.words ? DONE_MS : DONE_CHECK_MS,
      );
  }

  /** The notice's key was pressed: what it does, once; the capsule goes (P8). Null when what
   * shows has no key. */
  takeNoticeAct(): NoticeAct | null {
    const view = this.view;
    if (view.kind !== "notice" || !view.act) return null;
    this.show({ kind: "hidden", closing: "fast" });
    return view.act;
  }

  /** A view with a sheet, told the room its display gives the sheet (P7): the display it stays
   * on, or the press's for a new one. */
  private withRoom(view: CapsuleView, stay: boolean): CapsuleView {
    if (
      view.kind !== "answer" &&
      view.kind !== "questions" &&
      view.kind !== "review" &&
      view.kind !== "listening"
    )
      return view;
    return { ...view, ...sheetRoom(this.area(stay)) };
  }

  /** The work area the window stands on: the display it is on (`stay`), else the display of the
   * window the user works in, else the pointer's. */
  private area(stay: boolean): Area {
    if (stay && this.made) {
      const { x, y } = this.made.getBounds();
      return screen.getDisplayNearestPoint({ x, y }).workArea;
    }
    if (this.pressWindow) return screen.getDisplayMatching(this.pressWindow).workArea;
    return screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  }

  /** The pointer crossed onto the empty glass (true) or onto the sheet or the bar (false). */
  glass(over: boolean): void {
    this.overGlass = over;
    this.mouse();
  }

  /** Who gets the mouse (P-R206): nothing to press, the app behind always; else the app behind
   * over the empty glass (its moves still forwarded, so the page can say when the pointer reaches
   * the sheet or the bar), and the capsule over those. Electron forwards on macOS and Windows. */
  private mouse(): void {
    const window = this.open();
    if (!pressable(this.view)) window.setIgnoreMouseEvents(true);
    else if (this.overGlass) window.setIgnoreMouseEvents(true, { forward: true });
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
    // Its view is drawn at this size, or will be a frame after the window took its new one.
    clearTimeout(this.revealTimer);
    if (grown) this.revealTimer = setTimeout(() => this.reveal(), REDRAW_MS);
    else this.reveal();
  }

  /** The view waiting to show shows. */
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
   * inside its window: the empty glass is not the capsule (P-R206). A renderer that has reported
   * no boxes yet is measured by the window. */
  contains(x: number, y: number): boolean {
    if (this.view.kind === "hidden" || !this.made) return false;
    const { x: left, y: top, width, height } = this.made.getBounds();
    const inside = (box: SolidBox) =>
      x >= box.x && x < box.x + box.width && y >= box.y && y < box.y + box.height;
    if (this.solid.length === 0) return inside({ x: left, y: top, width, height });
    return this.solid.some((box) => inside({ ...box, x: left + box.x, y: top + box.y }));
  }

  /** The user's Sounds switch (P14): the capsule plays its tones only while it is on. Kept until
   * the window is made, which tells its renderer first (`open`): the switch never makes it. */
  setSounds(on: boolean): void {
    this.sounds = on;
    if (this.made) this.send(capsuleEdge.part.onSounds, on);
  }

  /** The user's Show the capsule in recordings switch (D4): screen recordings, screenshots and
   * screen shares see the capsule only while it is on. Compose's own picture never holds it either
   * way, as it is taken by window id
   * (docs/adr/2026-10-14-the-capsule-is-a-system-wide-panel-hidden-from-recordings-light-only.md).
   * Kept until the window is made, as the Sounds switch is. */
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

  /** On the screen, drawn. */
  private appear(): void {
    const window = this.open();
    if (parksBy(this.platform) === "hidden" && !window.isVisible()) window.showInactive();
    window.setOpacity(1);
  }

  /** The next press starts as the capsule alone; its renderer says how tall it is from there. */
  private park(): void {
    const window = this.open();
    window.setOpacity(0);
    if (parksBy(this.platform) === "hidden") window.hide();
    this.height = LEAST_HEIGHT;
  }

  /** On the work area's foot (old Atlas ADR-1523): the renderer keeps the capsule's shadow room
   * inside the window, so the capsule sits where it always did. */
  private place(stay: boolean): void {
    const window = this.open();
    const area = this.area(stay);
    if (!stay) this.atPointer = this.pressWindow === null;
    window.setBounds(
      capsuleBounds({ area, height: this.height, width: WIDTH, topMargin: TOP_MARGIN }),
    );
  }
}

/** A timing to a tenth of a millisecond. */
const round = (ms: number): number => Math.round(ms * 10) / 10;
