// How far Atlas is out of reach: one state kept by main from every socket and sign-in check, which
// the tray and the window's banner both read.
import type { SocketConnectionState } from "./chat-socket";
import {
  type CheckAnswer,
  isPlanVerdict,
  PLAN_WORDS,
  type PlanVerdict,
  type SignInVerdict,
} from "./sign-in-verdict";

export const OFFLINE_AFTER_MS = 20_000;
/** How long Atlas may sit with no open socket while `/health` still answers before moving to
 * offline instead of staying stuck on Connecting or Reconnecting indefinitely. */
export const STALLED_OFFLINE_AFTER_MS = 60_000;

/** `unknown`: nothing has opened or answered yet. `checking`: not reached since Atlas started;
 * `reconnecting`: a socket was open and none is now; `offline`: unanswered for 20 s, the checks
 * failing. The sign-in's verdicts: the server refuses this computer's sign-in, there is none, or
 * the Account's Plan stops Atlas. */
export type Reach =
  | "unknown"
  | "open"
  | "checking"
  | "reconnecting"
  | "offline"
  | "signed-out"
  | "not-set-up"
  | PlanVerdict;

export type SocketName = "compose" | "window";

/** What each state says: `tray`, the tray's short status; `banner`, the window's banner (its
 * accessible name and words), none where the window shows no banner (reached, not known yet, or a
 * takeover says it); `askFailed`, why a page's ask got no answer. */
export interface ReachWords {
  tray: string;
  banner: { name: string; words: string } | null;
  askFailed: string;
}

/** The one phrase for Atlas out of reach: a page's ask, a press that could not go and the capsule
 * all say it; the tray keeps its own words. */
export const OUT_OF_REACH = "Atlas can't be reached.";
const NOT_CONNECTED = OUT_OF_REACH;

/** Said after it only where something kept is on the page. */
export const SHOWING_LAST = "Showing what it last had.";

/** What a card's press that never left this computer says once it failed, in the window and the
 * capsule alike: past tense, so the user knows nothing was sent. `OUT_OF_REACH` stays the line a
 * card waits under before a press. */
export const NOT_SENT = "Atlas couldn't be reached, so nothing was done.";

/** How long Atlas is out of reach before the window and the capsule say so and their main keys
 * wait; a drop that heals inside it says nothing. */
export const SAY_OUT_OF_REACH_MS = 2_000;

const takenOver = (tray: string): ReachWords => ({
  tray,
  banner: null,
  askFailed: NOT_CONNECTED,
});

export const REACH_WORDS: Record<Reach, ReachWords> = {
  open: { tray: "Connected", banner: null, askFailed: "Atlas hit a problem answering that." },
  unknown: {
    tray: "Checking connection…",
    banner: null,
    askFailed: "Atlas hit a problem answering that.",
  },
  checking: {
    tray: "Checking connection…",
    banner: { name: "Connecting", words: "Connecting to Atlas…" },
    askFailed: NOT_CONNECTED,
  },
  reconnecting: {
    tray: "Reconnecting…",
    banner: { name: "Reconnecting", words: "Reconnecting to Atlas…" },
    askFailed: NOT_CONNECTED,
  },
  offline: {
    tray: "Offline",
    banner: { name: "Offline", words: OUT_OF_REACH },
    askFailed: NOT_CONNECTED,
  },
  "signed-out": takenOver("Signed out"),
  "not-set-up": takenOver("Not set up"),
  "no-plan": takenOver(PLAN_WORDS["no-plan"].tray),
  "setting-up": takenOver(PLAN_WORDS["setting-up"].tray),
  full: takenOver(PLAN_WORDS.full.tray),
  locked: takenOver(PLAN_WORDS.locked.tray),
};

/** What a window shows: main's one state (`atlas`), except that while Atlas is reached and this
 * window's own chat socket (`own`) isn't open, this chat isn't connected, so it says Checking
 * connection until `ownOffline` (20 s down) moves the window to Offline (the tray still says
 * Connected: Atlas is). */
export function windowReach(atlas: Reach, own: SocketConnectionState, ownOffline = false): Reach {
  const ownDown = own === "connecting" || own === "reconnecting";
  if (atlas !== "open" || !ownDown) return atlas;
  return ownOffline ? "offline" : "checking";
}

function isTakeover(reach: Reach): boolean {
  return reach === "signed-out" || reach === "not-set-up" || isPlanVerdict(reach);
}

/** The one state: fed each socket's moves and each check's verdict, it says the reach and tells
 * `onChange` listeners each time it changes, the 20 s mark included. */
export class AtlasReach {
  private readonly sockets = new Map<SocketName, SocketConnectionState>();
  private lastAnswer: CheckAnswer | null = null;
  private everOpen = false;
  private answeredAt = Date.now();
  private downSince = Date.now();
  private current: Reach = "unknown";
  private offlineAt: ReturnType<typeof setTimeout> | null = null;
  private readonly listeners = new Set<(reach: Reach) => void>();
  private asked = 0;

  get reach(): Reach {
    return this.current;
  }

  /** The last word on this computer's sign-in: a check's, or `signed-in` when a socket opened. */
  get verdict(): SignInVerdict | null {
    return this.lastAnswer?.verdict ?? null;
  }

  onChange(listener: (reach: Reach) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /** A socket moved; `closed` is one gone (a window that closed, Atlas quitting). */
  socket(name: SocketName, state: SocketConnectionState): void {
    const wasOpen = this.anyOpen();
    if (state === "closed") this.sockets.delete(name);
    else this.sockets.set(name, state);
    if (wasOpen && !this.anyOpen()) {
      const now = Date.now();
      this.answeredAt = now;
      this.downSince = now;
    }
    if (state === "open") {
      this.everOpen = true;
      this.hear({ verdict: "signed-in", keyRefused: false });
    } else this.settle();
  }

  hear(answer: CheckAnswer): void {
    const wasTakeover = isTakeover(this.current);
    this.asked += 1;
    this.lastAnswer = answer;
    if (answer.verdict !== "unreachable") this.answeredAt = Date.now();
    if (wasTakeover && answer.verdict === "signed-in") this.downSince = Date.now();
    this.settle();
  }

  /** Ask `ask` for a verdict; heard unless a socket opened or another verdict came meanwhile. */
  async check(ask: () => Promise<CheckAnswer>): Promise<SignInVerdict> {
    const mine = ++this.asked;
    const answer = await ask();
    if (mine === this.asked) this.hear(answer);
    return answer.verdict;
  }

  private anyOpen(): boolean {
    return [...this.sockets.values()].includes("open");
  }

  private settle(): void {
    if (this.offlineAt) clearTimeout(this.offlineAt);
    this.offlineAt = null;
    const reach = this.now();
    if (reach === "reconnecting" || reach === "checking") {
      const now = Date.now();
      const stallLeft = this.downSince + STALLED_OFFLINE_AFTER_MS - now;
      const left =
        this.verdict === "unreachable"
          ? Math.min(this.answeredAt + OFFLINE_AFTER_MS - now, stallLeft)
          : stallLeft;
      this.offlineAt = setTimeout(() => this.settle(), Math.max(0, left));
    }
    if (reach === this.current) return;
    this.current = reach;
    for (const listener of this.listeners) listener(reach);
  }

  /** A refused key is signed out even while a socket it opened earlier still looks open: a
   * socket opening is heard as `signed-in` and replaces the verdict. */
  private now(): Reach {
    const verdict = this.verdict;
    if (this.lastAnswer?.keyRefused) return "signed-out";
    if (this.anyOpen()) return "open";
    if (verdict === "signed-out" || verdict === "not-set-up") return verdict;
    if (verdict && isPlanVerdict(verdict)) return verdict;
    if ([...this.sockets.values()].includes("not-set-up")) return "not-set-up";
    const now = Date.now();
    if (verdict === "unreachable" && now - this.answeredAt >= OFFLINE_AFTER_MS) return "offline";
    if (now - this.downSince >= STALLED_OFFLINE_AFTER_MS && (this.everOpen || verdict !== null))
      return "offline";
    if (this.everOpen) return "reconnecting";
    return verdict === null ? "unknown" : "checking";
  }
}
