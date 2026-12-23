// Whether Atlas can be reached, as this window shows it: main's one state with this window's own
// chat
// socket (ported from old Atlas apps/desktop/src/renderer/lib/window-connection.ts).
import { useStore } from "@nanostores/react";
import { atom, onMount, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";
import type { SocketConnectionState, EngineClient } from "../api";
import type { MainReach, Reach, SignInVerdict } from "../api/sign-in";
import { OFFLINE_AFTER_MS, SAY_OUT_OF_REACH_MS, windowReach } from "../../shared/reach";
import { isPlanVerdict } from "../../shared/sign-in-verdict";
import { oneTimer } from "../lib/timers";
import { setWindowShown } from "./window-visibility";

export type { Reach };

export interface ReachStore {
  readonly $reach: ReadableAtom<Reach>;
  /** Whether a press the user made waits for this window's first socket
   * (`EngineClient.pressHeld`). */
  readonly $pressHeld: ReadableAtom<boolean>;
  /** Ask the server now, as the user's Check again does; resolves with its answer. */
  checkNow(): Promise<SignInVerdict>;
}

/** How often the window asks main whether Atlas can be reached while it can't, shown and hidden. */
export const SOON_MS = 1_000;
export const HIDDEN_MS = 10_000;
const PLAN_MS = 5_000;

export function createReach(engine: EngineClient, main: MainReach): ReachStore {
  const $reach = atom<Reach>("unknown");
  const next = oneTimer();
  const ownTimer = oneTimer();
  let asked = 0;
  let atlasReach: Reach = "unknown";
  let mainHasSaid = false;
  let ownSocket: SocketConnectionState = engine.state;
  let ownOffline = false;
  let lastVerdict: SignInVerdict | null = null;
  let onScreen = true;
  let shownChanged = false;

  const ownDown = () => ownSocket === "connecting" || ownSocket === "reconnecting";

  const showReach = () => {
    $reach.set(windowReach(atlasReach, ownSocket, ownOffline));
  };

  const syncOwnTimer = (reset = false) => {
    if (atlasReach !== "open" || !ownDown()) {
      ownTimer.cancel();
      ownOffline = false;
      return;
    }
    if (reset) {
      ownTimer.cancel();
      ownOffline = false;
    }
    if (!ownOffline && !ownTimer.armed()) {
      ownTimer.start(OFFLINE_AFTER_MS, () => {
        ownOffline = true;
        showReach();
      });
    }
  };

  const checkLater = (ms: number) => {
    next.start(ms, () => void checkNow());
  };

  const afterCheck = (verdict: SignInVerdict) => {
    const was = lastVerdict;
    lastVerdict = verdict;
    if (verdict === "signed-out" || verdict === "not-set-up") return;
    if (verdict === "signed-in" && was !== "signed-in") engine.reachable();
    if (verdict === "signed-in" || isPlanVerdict(verdict))
      checkLater(onScreen ? PLAN_MS : HIDDEN_MS);
    else checkLater(onScreen ? SOON_MS : HIDDEN_MS);
  };

  const checkNow = async (): Promise<SignInVerdict> => {
    next.cancel();
    if (ownSocket !== engine.state) {
      ownSocket = engine.state;
      syncOwnTimer();
      showReach();
    }
    const mine = ++asked;
    const verdict = await main.check();
    if (mine === asked && engine.state !== "open") afterCheck(verdict);
    return verdict;
  };

  const mainSays = (reach: Reach) => {
    const becameOpen = reach === "open" && atlasReach !== "open";
    mainHasSaid = true;
    atlasReach = reach;
    syncOwnTimer(becameOpen);
    showReach();
    if (becameOpen && engine.state !== "open") engine.reachable();
  };

  const shown = (now: boolean) => {
    shownChanged = true;
    onScreen = now;
    setWindowShown(now);
    if (now && next.armed()) void checkNow();
  };

  let wasOpen = false;
  const follow = (state: SocketConnectionState) => {
    main.report(state);
    if (state !== "connecting") {
      ownSocket = state;
      syncOwnTimer();
      showReach();
    }
    asked += 1;
    next.cancel();
    const dropped = wasOpen && state !== "open";
    wasOpen = state === "open";
    if (state === "open" || state === "closed" || state === "not-set-up") {
      lastVerdict = null;
      return;
    }
    if (dropped && $reach.get() !== "signed-out") void checkNow();
    else if ($reach.get() !== "signed-out") checkLater(SOON_MS);
  };

  onMount($reach, () => {
    let mounted = true;
    shownChanged = false;
    const stopMain = main.onChange(mainSays);
    const stopShown = main.onShown(shown);
    void main.isShown().then((now) => {
      if (mounted && !shownChanged) {
        onScreen = now;
        setWindowShown(now);
      }
    });
    void main.now().then((reach) => {
      if (!mainHasSaid) mainSays(reach);
    });
    follow(engine.state);
    const stop = engine.onState(follow);
    return () => {
      mounted = false;
      stop();
      stopMain();
      stopShown();
      next.cancel();
      ownTimer.cancel();
      ownOffline = false;
      onScreen = true;
      setWindowShown(true);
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

export { SAY_OUT_OF_REACH_MS };

const shownReaches = new WeakMap<ReadableAtom<Reach>, ReadableAtom<Reach>>();
const OUT: ReadonlySet<Reach> = new Set(["checking", "reconnecting"]);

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

/** The reach as the window says it and its keys follow it; open outside the main window. While a
 * press waits for the window's first socket it says connecting at once. */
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

/**
 * Main keys wait while Atlas has been out of reach for 2 s or more; a press is never queued or
 * replayed.
 */
export function useKeysWait(): boolean {
  const reach = useShownReach();
  return reach === "checking" || reach === "reconnecting" || reach === "offline";
}

export function useOutOfReachSince(): number | null {
  const reach = use(ReachContext)?.$reach;
  return useStore(reach ? outOfReachSince(reach) : NEVER_OUT);
}
