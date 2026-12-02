// Atlas's own window as a Compose press reaches it
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md): whether it is in front, and the
// rep's words handed to it, which it takes at once and then answers with what they did; over IPC,
// the bridge's `compose` (AtlasWindow), and in the capsule's words (capsuleSays).
import type { CueKind, HeardOutcome, WordsHeard } from "../../preload/bridge";
import type { CapsuleView } from "../listening";
import { WHICH } from "./capsule-words";
import { tell } from "../answer";
import { composeEdge } from "../../preload/edges/compose";

export interface AtlasWindowPort {
  /** Focused, and the screen it shows takes the key (no takeover in front): read as the key goes
   * down. */
  inFront(): boolean;
  /** The screen it shows takes the key, focused or not. */
  takesKey(): boolean;
  /** Hands the words over; the window takes them only `within` ms of now, so words it takes late
   * are never also run as an ordinary press. `confirmed`: the user sent them from the capsule's
   * review, so the window puts them in as they are. */
  hand(words: string, within: number, confirmed?: boolean): HandOver;
  /** The key is down over the window (true) or let go (false): its lit card's light answers it
   * (P12). */
  pressing?(down: boolean): void;
  /** The capsule holds the words (questions stand there) (true) or no longer does (false): the
   * window prints no say line meanwhile, since a word said then goes to the capsule (P-R199 c). */
  capsuleHolds?(on: boolean): void;
}

/** Words handed to Atlas's window. */
export interface HandOver {
  /** Resolves once the window has the words; never, when it can't take them (loading, hung). */
  readonly taken: Promise<void>;
  /** What the words did, once the window has worked it out. */
  readonly outcome: Promise<HeardOutcome>;
  /** The press stopped: the window drops the words if it hasn't acted on them yet. */
  drop(): void;
}

/** How long the window has to take the words before they run as an ordinary press. */
export const TAKE_MS = 1_500;
/** How long it has, once it took them, to say what they did: past its own socket's 30-second
 * bound on reading them, so only a window that went away runs it out. */
export const ANSWER_MS = 45_000;

/** The window must take words this long before main gives up on them, so its word that it took
 * them reaches main in time. */
const LEEWAY_MS = 250;

/** The main window's page as main reaches it: Electron's WebContents. */
export interface WindowPage {
  send(channel: string, ...args: unknown[]): void;
  isLoading(): boolean;
  isCrashed(): boolean;
}

interface Waiting {
  page: WindowPage;
  take: () => void;
  answer: (outcome: HeardOutcome) => void;
}

/**
 * Atlas's window over IPC. Its page says whether the screen it shows takes the key
 * (`compose:takes-key`); words go to it as `compose:heard`, which it takes (`compose:taken`) and
 * answers (`compose:outcome`), or drops when told (`compose:drop`). Only the main window's page is
 * heard, and a page loading or crashed isn't in front (one not listening yet never takes the
 * words, so they run as an ordinary press).
 */
export class AtlasWindow implements AtlasWindowPort {
  private said: { page: WindowPage; takes: boolean } | null = null;
  private readonly waiting = new Map<string, Waiting>();

  constructor(
    private readonly ports: {
      /** The main window's page; null while it is closed for good. */
      page: () => WindowPage | null;
      /** Whether the main window has the focus. */
      focused: () => boolean;
      newId: () => string;
      now: () => number;
    },
  ) {}

  inFront(): boolean {
    return this.ports.focused() && this.takesKey();
  }

  takesKey(): boolean {
    const page = this.ports.page();
    return (
      !!page &&
      this.said?.page === page &&
      this.said.takes &&
      !page.isLoading() &&
      !page.isCrashed()
    );
  }

  hand(words: string, within: number, confirmed = false): HandOver {
    const page = this.ports.page();
    const id = this.ports.newId();
    let take: () => void = () => undefined;
    let answer: (outcome: HeardOutcome) => void = () => undefined;
    const taken = new Promise<void>((resolve) => (take = resolve));
    const outcome = new Promise<HeardOutcome>((resolve) => (answer = resolve));
    if (page) {
      this.waiting.set(id, { page, take, answer });
      const heard: WordsHeard = {
        id,
        words,
        takeBy: this.ports.now() + within - LEEWAY_MS,
        ...(confirmed && { confirmed: true as const }),
      };
      tell(page, composeEdge.channels.heard, heard);
    }
    return {
      taken,
      outcome,
      drop: () => {
        if (this.waiting.delete(id) && page) tell(page, composeEdge.channels.drop, id);
      },
    };
  }

  pressing(down: boolean): void {
    const page = this.ports.page();
    if (page) tell(page, composeEdge.part.onPressing, down);
  }

  capsuleHolds(on: boolean): void {
    const page = this.ports.page();
    if (page) tell(page, composeEdge.part.onCapsuleHolds, on);
  }

  /** A page said whether the screen it shows takes the key. */
  saidTakesKey(page: WindowPage, takes: boolean): void {
    if (page === this.ports.page()) this.said = { page, takes };
  }

  /** A page took these words. */
  took(page: WindowPage, id: string): void {
    const waiting = this.waiting.get(id);
    if (waiting?.page === page) waiting.take();
  }

  /** A page said what these words did. */
  answered(page: WindowPage, id: string, outcome: HeardOutcome): void {
    const waiting = this.waiting.get(id);
    if (waiting?.page !== page) return;
    this.waiting.delete(id);
    waiting.answer(outcome);
  }
}

/** What the capsule says of what the words did, and the sound it makes (FIX-SPEC-PILL P4): done
 * in four words with the success sound when something was done (the window says it whole, so no
 * sentence is printed twice); the check alone and no sound when the words went into the window,
 * to be read there; a refusal or a choice in the bar. */
export function capsuleSays(outcome: Exclude<HeardOutcome, { kind: "unhandled" | "review" }>): {
  view: CapsuleView;
  cue: CueKind | null;
} {
  switch (outcome.kind) {
    case "acted":
      return { view: { kind: "done", words: outcome.short }, cue: "success" };
    case "refused":
      // A card that needs a click names it: `Open` shows it in the window (P8).
      return {
        view: outcome.card
          ? {
              kind: "notice",
              text: outcome.notice,
              act: { label: "Open", does: "open-card", card: outcome.card },
            }
          : { kind: "notice", text: outcome.notice },
        cue: "cancel",
      };
    case "which":
      // Both phrases are on the page in front of the user: the capsule says so in one row (P34).
      return { view: { kind: "notice", text: WHICH }, cue: "cancel" };
    case "sent":
      return { view: { kind: "done", words: null }, cue: null };
    case "asked":
      // The question is on the lit card in the window (Q-R7): no words, no check, no sound.
      return { view: { kind: "hidden" }, cue: null };
  }
}
