// Whether Atlas can be reached, as this window shows it (old Atlas apps/desktop/src/renderer/lib/
// window-connection.ts): main's one connection state (`shared/reach.ts`), which the tray reads
// too, with this window's own chat socket (`windowReach`): while Atlas is reached and only this
// window's socket is down, this chat says Checking connection and the tray still Connected. The
// window owns its chat socket and reports each move of it to main, which counts it with
// Compose's; while it isn't open the window asks the sign-in check, which tells a server that
// refuses this computer's token from one that doesn't answer, every second while the window is on
// screen however long Atlas has been out of reach (every 10 s while it is hidden or minimised, and
// at once when it is shown again), and an answer that Atlas is there, or main saying it reached
// Atlas, has the socket dial at once: Atlas back shows as connected within about a second, not at
// the end of the socket's grown wait.
import { useStore } from "@nanostores/react";
import { atom, onMount, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";
import type { ConnectionState, EngineClient } from "../api";
import type { MainReach, Reach, SignInVerdict } from "../api/sign-in";
import { SAY_OUT_OF_REACH_MS, windowReach } from "../../shared/reach";
import { isPlanVerdict } from "../../shared/sign-in-verdict";
import { oneTimer } from "../lib/timers";

export type { Reach };

export interface ReachStore {
  readonly $reach: ReadableAtom<Reach>;
  /** Whether a press the user made waits for this window's first socket
   * (`EngineClient.pressHeld`). */
  readonly $pressHeld: ReadableAtom<boolean>;
  /** Ask the server now, as the user's Check again does; resolves with its answer. */
  checkNow(): Promise<SignInVerdict>;
}

/** Between checks while this window's socket isn't open and the window is on screen, offline
 * included; also how long a socket opening as the window opens gets before the first check, so a
 * normal start asks nothing. */
const SOON_MS = 1_000;
/** Between checks while the window is hidden or minimised: nobody is looking, so a long outage
 * isn't asked about every second. */
const HIDDEN_MS = 10_000;
/** Between checks while a Plan stops Atlas: paying, or the build, moves the window on by itself. */
const PLAN_MS = 5_000;

export function createReach(engine: EngineClient, main: MainReach): ReachStore {
  const $reach = atom<Reach>("unknown");
  const next = oneTimer();
  /** Bumped by every check and by every change of the socket, so a stale answer is dropped. */
  let asked = 0;
  /** Main's one state, as main last said it. */
  let atlasReach: Reach = "unknown";
  /** Whether main has said anything yet: its first answer doesn't undo a later change. */
  let mainHasSaid = false;
  /** This window's chat socket as its banner counts it: one still opening as the window opens
   * counts once the first check is asked, so a normal start shows nothing. */
  let ownSocket: ConnectionState = "closed";
  /** Whether this window is on screen, as main says; whether main has said it changed, so its
   * first answer doesn't undo a later change. */
  let onScreen = true;
  let shownChanged = false;

  /** The one place the window's state is made: main's, with this window's own socket. */
  const showReach = () => {
    $reach.set(windowReach(atlasReach, ownSocket));
  };

  const checkLater = (ms: number) => {
    next.start(ms, () => void checkNow());
  };

  const afterCheck = (verdict: SignInVerdict) => {
    // No more checks: Signed out's Check again asks, and a new token in place opens the socket.
    if (verdict === "signed-out" || verdict === "not-set-up") return;
    // The server takes the sign-in, so the socket dials now rather than at the end of a wait that
    // grew while Atlas was out of reach.
    if (verdict === "signed-in") engine.reachable();
    if (isPlanVerdict(verdict)) checkLater(PLAN_MS);
    else checkLater(onScreen ? SOON_MS : HIDDEN_MS);
  };

  const checkNow = async (): Promise<SignInVerdict> => {
    next.cancel();
    if (ownSocket !== engine.state) {
      ownSocket = engine.state;
      showReach();
    }
    const mine = ++asked;
    const verdict = await main.check();
    if (mine === asked && engine.state !== "open") afterCheck(verdict);
    return verdict;
  };

  const mainSays = (reach: Reach) => {
    mainHasSaid = true;
    atlasReach = reach;
    showReach();
    // Atlas answered on main's own socket: this window's, waiting its turn, dials now.
    if (reach === "open" && engine.state !== "open") engine.reachable();
  };

  /** Shown again with a check waiting: ask now, not at the end of the hidden window's wait. */
  const shown = (now: boolean) => {
    shownChanged = true;
    onScreen = now;
    if (now && next.armed()) void checkNow();
  };

  let wasOpen = false;
  const follow = (state: ConnectionState) => {
    main.report(state);
    if (state !== "connecting") {
      ownSocket = state;
      showReach();
    }
    asked += 1;
    next.cancel();
    const dropped = wasOpen && state !== "open";
    wasOpen = state === "open";
    if (state === "open" || state === "closed" || state === "not-set-up") return;
    if (dropped && $reach.get() !== "signed-out") void checkNow();
    else if ($reach.get() !== "signed-out") checkLater(SOON_MS);
  };

  onMount($reach, () => {
    const stopMain = main.onChange(mainSays);
    const stopShown = main.onShown(shown);
    void main.isShown().then((now) => {
      if (!shownChanged) onScreen = now;
    });
    void main.now().then((reach) => {
      if (!mainHasSaid) mainSays(reach);
    });
    follow(engine.state);
    const stop = engine.onState(follow);
    return () => {
      stop();
      stopMain();
      stopShown();
      next.cancel();
    };
  });

  const $pressHeld = atom(engine.pressHeld);
  onMount($pressHeld, () => {
    $pressHeld.set(engine.pressHeld);
    return engine.onPressHeld((held) => $pressHeld.set(held));
  });

  return { $reach, $pressHeld, checkNow };
}

export const ReachContext = createContext<ReachStore | null>(null);

export function useReach(): ReachStore {
  const reach = use(ReachContext);
  if (!reach) throw new Error("useReach outside the main window");
  return reach;
}

/** Atlas is offline: changes wait until it's back. */
export function useOffline(): boolean {
  return useStore(useReach().$reach) === "offline";
}

/** This window doesn't reach Atlas now, from the moment its socket drops: reconnecting, checking
 * or offline. A request sent meanwhile fails, so what would send one waits until Atlas is back. */
export function useOutOfReach(): boolean {
  const reach = useStore(useReach().$reach);
  return reach === "reconnecting" || reach === "checking" || reach === "offline";
}

const NO_WINDOW = atom<Reach>("open");

/** Where Atlas can be reached from now, outside the main window too (a preview): open there. */
export function useReachNow(): Reach {
  return useStore(use(ReachContext)?.$reach ?? NO_WINDOW);
}

const outSince = new WeakMap<ReadableAtom<Reach>, ReadableAtom<number | null>>();
const NEVER_OUT = atom<number | null>(null);

/** Since when this window has not reached Atlas (epoch ms), null while it does or before it ever
 * did: what a page last read stays on screen meanwhile, and Needs you says it may be out of date
 * from 5 s on (R147, re-keyed at the merge to main's reach, R2). */
function outOfReachSince($reach: ReadableAtom<Reach>): ReadableAtom<number | null> {
  let $since = outSince.get($reach);
  if ($since) return $since;
  const since = atom<number | null>(null);
  let reached = false;
  onMount(since, () =>
    $reach.subscribe((reach) => {
      if (reach === "open") {
        reached = true;
        since.set(null);
      } else if (reached && since.get() === null) since.set(Date.now());
    }),
  );
  outSince.set($reach, since);
  $since = since;
  return $since;
}

// How long Atlas is out of reach before the window says so: kept once in shared/reach.ts, which
// the capsule reads too (P-R202).
export { SAY_OUT_OF_REACH_MS };

const shownReaches = new WeakMap<ReadableAtom<Reach>, ReadableAtom<Reach>>();
const OUT: ReadonlySet<Reach> = new Set(["checking", "reconnecting"]);

/** The reach the window shows: main's, except that connecting and reconnecting show only once
 * they have lasted `SAY_OUT_OF_REACH_MS` (until then the window shows what it showed before); every
 * other state shows at once. */
function shownReach($reach: ReadableAtom<Reach>): ReadableAtom<Reach> {
  let $shown = shownReaches.get($reach);
  if ($shown) return $shown;
  const shown = atom<Reach>($reach.get());
  const later = oneTimer();
  onMount(shown, () => {
    const stop = $reach.subscribe((reach) => {
      const was = shown.get();
      if (!OUT.has(reach)) {
        later.cancel();
        shown.set(reach);
      } else if (was !== "open" && was !== "unknown") {
        // Already saying Atlas is out of reach (offline, or the other of the two): at once.
        shown.set(reach);
      } else if (!later.armed()) {
        later.start(SAY_OUT_OF_REACH_MS, () => shown.set($reach.get()));
      }
    });
    return () => {
      stop();
      later.cancel();
    };
  });
  shownReaches.set($reach, shown);
  $shown = shown;
  return $shown;
}

const NOT_HELD = atom(false);

/** The reach as the window says it and its keys follow it (`shownReach`); open outside the main
 * window. While a press waits for the window's first socket it says connecting at once, so the
 * press doesn't look like it did nothing; reads waiting alone keep the usual wait, so a start
 * whose socket opens at once shows nothing. */
export function useShownReach(): Reach {
  const store = use(ReachContext);
  const shown = useStore(store ? shownReach(store.$reach) : NO_WINDOW);
  const held = usePressHeld();
  return held && (shown === "unknown" || shown === "open") ? "checking" : shown;
}

/** Whether a press the user made waits for this window's first socket; never outside the main
 * window. */
export function usePressHeld(): boolean {
  return useStore(use(ReachContext)?.$pressHeld ?? NOT_HELD);
}

/** Main keys wait while Atlas has been out of reach for 2 s or more (RN2, R191): checking,
 * reconnecting or offline, as the top bar says it. A press is never queued or replayed. */
export function useKeysWait(): boolean {
  const reach = useShownReach();
  return reach === "checking" || reach === "reconnecting" || reach === "offline";
}

export function useOutOfReachSince(): number | null {
  const reach = use(ReachContext)?.$reach;
  return useStore(reach ? outOfReachSince(reach) : NEVER_OUT);
}
