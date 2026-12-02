// How far Atlas is out of reach: one state, kept by main (main/sign-in.ts) from every socket it
// hears of (Compose's own, and the window's chat socket, which the window reports) and every
// sign-in check made; the tray and the window's banner both read it, so they never disagree about
// Atlas. Any socket open is Atlas reached. A drop says Reconnecting; Atlas is offline only once it
// hasn't answered for 20 seconds (no socket open, no check answered) and the last check failed
// too, so a quick engine restart never says offline. A window shows that state with its own chat
// socket's (`windowReach`), and the words for each state are one table (`REACH_WORDS`). The
// website, with no main, keeps one of its own (web/bridge.ts).
import type { ConnectionState } from "./chat-socket";
import { isPlanVerdict, PLAN_WORDS, type PlanVerdict, type SignInVerdict } from "./sign-in-verdict";

/** How long Atlas goes unanswered, its checks failing, before it is offline. */
export const OFFLINE_AFTER_MS = 20_000;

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

/** The sockets main hears of: Compose's, its own, and the window's chat socket. */
export type SocketName = "compose" | "window";

/** What each state says: `tray`, the tray's short status; `banner`, the window's banner (its
 * accessible name and words), none where the window shows no banner (reached, not known yet, or a
 * takeover says it); `askFailed`, why a page's ask got no answer. */
export interface ReachWords {
  tray: string;
  banner: { name: string; words: string } | null;
  askFailed: string;
}

/** The one phrase for Atlas out of reach (R191, P-R202): a page's ask, a press that could not go
 * and the capsule all say this; the tray keeps its own words. */
export const OUT_OF_REACH = "Atlas can't be reached.";
const NOT_CONNECTED = OUT_OF_REACH;

/** What a card's press that never left this computer says once it failed, in the window and the
 * capsule alike: past tense, so the user knows nothing was sent. `OUT_OF_REACH` stays the line a
 * card waits under before a press. */
export const NOT_SENT = "Atlas couldn't be reached, so nothing was done.";

/** How long Atlas is out of reach before the window and the capsule say so and their main keys
 * wait (R191, RN2, P-R202): a drop that heals inside it says nothing and leaves every key as it
 * was. */
export const SAY_OUT_OF_REACH_MS = 2_000;

/** Signed out, not set up, or a Plan that stops Atlas: a takeover says it, not a banner. */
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
    // R191: the window's first connection reads as the pair of Reconnecting; the tray keeps main's.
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
    // The window says it in the top bar's one line (R29, R31: TopBar.tsx `BarLine`), in the FE
    // pass's words; the tray keeps "Offline".
    banner: { name: "Offline", words: "Atlas can't be reached. Showing what it last had." },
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
 * connection (the tray still says Connected: Atlas is). */
export function windowReach(atlas: Reach, own: ConnectionState): Reach {
  const ownDown = own === "connecting" || own === "reconnecting";
  return atlas === "open" && ownDown ? "checking" : atlas;
}

/** The one state: fed each socket's moves and each check's verdict, it says the reach and tells
 * `onChange` listeners each time it changes, the 20 s mark included. */
export class AtlasReach {
  private readonly sockets = new Map<SocketName, ConnectionState>();
  private lastVerdict: SignInVerdict | null = null;
  private everOpen = false;
  /** When Atlas last answered: its last open socket dropping, a check the server answered, or
   * Atlas starting. Offline counts from here. */
  private answeredAt = Date.now();
  private current: Reach = "unknown";
  private offlineAt: ReturnType<typeof setTimeout> | null = null;
  private readonly listeners = new Set<(reach: Reach) => void>();
  /** Bumped by every check asked and every verdict heard, so a stale answer is dropped. */
  private asked = 0;

  get reach(): Reach {
    return this.current;
  }

  /** The last word on this computer's sign-in: a check's, or `signed-in` when a socket opened. */
  get verdict(): SignInVerdict | null {
    return this.lastVerdict;
  }

  onChange(listener: (reach: Reach) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /** A socket moved; `closed` is one gone (a window that closed, Atlas quitting). */
  socket(name: SocketName, state: ConnectionState): void {
    const wasOpen = this.anyOpen();
    if (state === "closed") this.sockets.delete(name);
    else this.sockets.set(name, state);
    if (wasOpen && !this.anyOpen()) this.answeredAt = Date.now();
    if (state === "open") {
      this.everOpen = true;
      this.hear("signed-in");
    } else this.settle();
  }

  hear(verdict: SignInVerdict): void {
    this.asked += 1;
    this.lastVerdict = verdict;
    if (verdict !== "unreachable") this.answeredAt = Date.now();
    this.settle();
  }

  /** Ask `ask` for a verdict; heard unless a socket opened or another verdict came meanwhile. */
  async check(ask: () => Promise<SignInVerdict>): Promise<SignInVerdict> {
    const mine = ++this.asked;
    const verdict = await ask();
    if (mine === this.asked) this.hear(verdict);
    return verdict;
  }

  private anyOpen(): boolean {
    return [...this.sockets.values()].includes("open");
  }

  private settle(): void {
    if (this.offlineAt) clearTimeout(this.offlineAt);
    this.offlineAt = null;
    const reach = this.now();
    if (reach === "reconnecting" || reach === "checking") {
      if (this.lastVerdict === "unreachable") {
        const left = this.answeredAt + OFFLINE_AFTER_MS - Date.now();
        this.offlineAt = setTimeout(() => this.settle(), left);
      }
    }
    if (reach === this.current) return;
    this.current = reach;
    for (const listener of this.listeners) listener(reach);
  }

  private now(): Reach {
    if (this.anyOpen()) return "open";
    const verdict = this.lastVerdict;
    if (verdict === "signed-out" || verdict === "not-set-up") return verdict;
    if (verdict && isPlanVerdict(verdict)) return verdict;
    if ([...this.sockets.values()].includes("not-set-up")) return "not-set-up";
    const unanswered = Date.now() - this.answeredAt;
    if (verdict === "unreachable" && unanswered >= OFFLINE_AFTER_MS) return "offline";
    if (this.everOpen) return "reconnecting";
    return verdict === null ? "unknown" : "checking";
  }
}
