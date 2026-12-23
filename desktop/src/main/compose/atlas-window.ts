// Atlas's own window as a Compose press reaches it
// (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md).
import type {
  CueKind,
  HeardOutcome,
  WordsHeard,
  WindowOutcome,
  WindowReply,
} from "../../preload/bridge";
import type { CapsuleView } from "../listening";
import { WHICH } from "./capsule-words";
import { tell } from "../answer";
import { composeEdge } from "../../preload/edges/compose";

export interface AtlasWindowPort {
  /** Focused, and the screen it shows takes the key (no takeover in front): read as the key goes
   * down. */
  inFront(): boolean;
  takesKey(): boolean;
  /** Hands the words over; the window takes them only `within` ms of now, so words it takes late
   * are never also run as an ordinary press. */
  hand(words: string, within: number): HandOver;
  /** The key is down over the window (true) or let go (false): its lit card's light answers it. */
  pressing?(down: boolean): void;
  /** The capsule holds the words (true) or no longer does (false): the window prints no say line
   * meanwhile, since a word said then goes to the capsule. */
  capsuleHolds?(on: boolean): void;
}

export type Handed =
  HeardOutcome | (Extract<WindowOutcome, { kind: "following" }> & { reply: Promise<WindowReply> });

export interface HandOver {
  /** Resolves once the window has the words; never, when it can't take them (loading, hung). */
  readonly taken: Promise<void>;
  readonly outcome: Promise<Handed>;
  /** The press stopped: the window drops the words if it hasn't acted on them yet. */
  drop(forget?: "forget"): void;
}

/** How long the window has to take the words before they run as an ordinary press. */
export const TAKE_MS = 1_500;
/** How long it has, once it took them, to say what they did: past its own socket's 30-second
 * bound on reading them, so only a window that went away runs it out. */
export const ANSWER_MS = 45_000;

/** The window must take words this long before main gives up on them, so its word that it took
 * them reaches main in time. */
const LEEWAY_MS = 250;

export interface WindowPage {
  send(channel: string, ...args: unknown[]): void;
  isLoading(): boolean;
  isCrashed(): boolean;
}

interface Waiting {
  page: WindowPage;
  take: () => void;
  answer: (outcome: Handed) => void;
  reply?: (reply: WindowReply) => void;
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
      page: () => WindowPage | null;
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

  hand(words: string, within: number): HandOver {
    const page = this.ports.page();
    const id = this.ports.newId();
    let take: () => void = () => undefined;
    let answer: (outcome: Handed) => void = () => undefined;
    const taken = new Promise<void>((resolve) => (take = resolve));
    const outcome = new Promise<Handed>((resolve) => (answer = resolve));
    if (page) {
      this.waiting.set(id, { page, take, answer });
      const heard: WordsHeard = {
        id,
        words,
        takeBy: this.ports.now() + within - LEEWAY_MS,
      };
      tell(page, composeEdge.channels.heard, heard);
    }
    return {
      taken,
      outcome,
      drop: (forget) => {
        const waiting = this.waiting.get(id);
        if (!waiting || !page) return;
        this.waiting.delete(id);
        waiting.reply?.({ kind: "interrupted" });
        tell(page, composeEdge.channels.drop, forget ? { forget: id } : id);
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

  saidTakesKey(page: WindowPage, takes: boolean): void {
    if (page === this.ports.page()) this.said = { page, takes };
  }

  took(page: WindowPage, id: string): void {
    const waiting = this.waiting.get(id);
    if (waiting?.page === page) waiting.take();
  }

  answered(page: WindowPage, id: string, outcome: WindowOutcome): void {
    const waiting = this.waiting.get(id);
    if (waiting?.page !== page) return;
    if (waiting.reply) {
      if (outcome.kind !== "reply") return;
      this.waiting.delete(id);
      waiting.reply(outcome.reply);
    } else if (outcome.kind === "following") {
      const reply = new Promise<WindowReply>((resolve) => {
        waiting.reply = resolve;
      });
      waiting.answer({ ...outcome, reply });
    } else if (outcome.kind !== "reply") {
      this.waiting.delete(id);
      waiting.answer(outcome);
    }
  }
}

/** What the capsule says of what the words did, and its sound: four words and the success sound
 * when something was done, the check alone when the words went into the window, a refusal or a
 * choice in the bar. */
export function capsuleSays(outcome: Exclude<HeardOutcome, { kind: "unhandled" }>): {
  view: CapsuleView;
  cue: CueKind | null;
} {
  switch (outcome.kind) {
    case "acted":
      return { view: { kind: "done", words: outcome.short }, cue: "success" };
    case "refused":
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
      return { view: { kind: "notice", text: WHICH }, cue: "cancel" };
    case "sent":
      return { view: { kind: "done", words: null }, cue: null };
    case "asked":
      return { view: { kind: "hidden" }, cue: null };
  }
}
