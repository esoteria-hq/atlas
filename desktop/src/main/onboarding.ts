// Onboarding and the permissions behind it (old Atlas apps/desktop/src/main/permission-ipc.ts).
import { app } from "electron";
import { answer } from "./answer";
import { onboardingEdge } from "../preload/edges/onboarding";
import { grantsEdge } from "../preload/edges/grants";
import { GRANT_KEYS, type GrantKey } from "../preload/bridge";
import { isCoachGrantKey } from "../preload/permission-coach";
import { type DesktopState, readDesktopState, writeDesktopState } from "./desktop-state";
import {
  askGrant,
  browserCallsLapsed,
  type GrantPorts,
  type GrantSnapshot,
  isHelperSwitch,
  lapsedWithAutomation,
  openGrantSettings,
  readGrantsWithAutomation,
  rememberedAfter,
  rememberedAutomationAfter,
  SYSTEM_EVENTS,
  withAllowed,
  withGrantedAutomation,
} from "./grants";
import { startPermissionCoach } from "./permission-coach/coach-window";
import { showLostGrants } from "./windows";
import type { Helper, ScreenRecordingObservation } from "./helper/commands";

export const LAPSE_CHECK_MS = 4_000;
/** Mac login-at-boot starts launch before WindowServer and tccd settle; wait longer before the
 * first lapse check so boot-time helper reads don't pull the hidden window forward falsely. */
export const LOGIN_LAPSE_CHECK_MS = 15_000;
/** Settle window before confirming a newly lost helper switch (`accessibility`, `input_monitoring`,
 * `screen_recording`), guarding against transient boot or Squirrel relaunch TCC attribution lag. */
const CONFIRM_LAPSE_MS = 2_500;
/** Coming back to the window checks again, at most this often. */
const RECHECK_MS = 60_000;

export const initialLapseDelayMs = (openedAtLogin: boolean): number =>
  openedAtLogin ? LOGIN_LAPSE_CHECK_MS : LAPSE_CHECK_MS;

export interface OnboardingPorts {
  grants: GrantPorts;
  state: { read(): DesktopState; write(state: DesktopState): void };
  onOnboarded(): void;
  showLostGrants(): void;
}

export function createOnboarding(ports: OnboardingPorts) {
  let state = ports.state.read();
  let lost: GrantKey[] = [];
  let screenRecording: { allowed: boolean; authoritative: boolean; order: number } | null = null;
  let observation = 0;
  let checkOrder = 0;
  const remember = (change: Partial<DesktopState>) => {
    state = { ...state, ...change };
    try {
      ports.state.write(state);
    } catch {
      // The next launch reads what was last written.
    }
  };
  const reportLost = (next: GrantKey[]) => {
    const newlyLost = next.some((key) => !lost.includes(key));
    lost = next;
    if (newlyLost) ports.showLostGrants();
  };
  const read = async (keys?: readonly GrantKey[]): Promise<GrantSnapshot> => {
    const began = ++observation;
    const snapshot = await readGrantsWithAutomation(ports.grants, keys);
    const now = snapshot.states;
    if (now.screen_recording !== "unknown") {
      if (!screenRecording || began > screenRecording.order)
        screenRecording = {
          allowed: now.screen_recording === "granted",
          authoritative: true,
          order: began,
        };
    }
    if (
      screenRecording &&
      (!keys || keys.includes("screen_recording")) &&
      (now.screen_recording !== "unknown" || !screenRecording.allowed)
    )
      now.screen_recording = screenRecording.allowed ? "granted" : "prompt";
    return snapshot;
  };
  const sameList = (a: readonly string[] | undefined, b: readonly string[]) =>
    a !== undefined && a.length === b.length && a.every((item, index) => item === b[index]);
  const rememberSeen = (snapshot: GrantSnapshot) => {
    const grantsSeen = withAllowed(state.grantsSeen, snapshot.states);
    const change: Partial<DesktopState> = {};
    if (grantsSeen.length !== state.grantsSeen.length) change.grantsSeen = grantsSeen;
    if (Object.keys(snapshot.automation).length > 0 && grantsSeen.includes("browser_calls")) {
      const base = state.automationSeen ?? [SYSTEM_EVENTS];
      const automationSeen = withGrantedAutomation(base, snapshot.automation);
      if (!sameList(state.automationSeen, automationSeen)) change.automationSeen = automationSeen;
    }
    if (Object.keys(change).length > 0) remember(change);
  };
  return {
    observeScreenRecording(value: ScreenRecordingObservation) {
      if (ports.grants.platform !== "darwin") return;
      if (
        value.source === "preflight" &&
        screenRecording?.authoritative &&
        !screenRecording.allowed
      )
        return;
      screenRecording = {
        allowed: value.allowed,
        authoritative: value.source === "capture",
        order: ++observation,
      };
      if (value.allowed) {
        if (!state.grantsSeen.includes("screen_recording"))
          remember({ grantsSeen: [...state.grantsSeen, "screen_recording"] });
        lost = lost.filter((key) => key !== "screen_recording");
      } else if (state.onboarded && state.grantsSeen.includes("screen_recording")) {
        reportLost([...lost.filter((key) => key !== "screen_recording"), "screen_recording"]);
      }
    },
    /** A running helper denied Accessibility may have a stale launch cache or a real lapse: mark
     * it off and re-read fresh so a granted Mac restarts the helper and a lapsed one alerts. */
    async observeAccessibilityDenied() {
      if (ports.grants.platform !== "darwin") return;
      ports.grants.readOff.add("accessibility");
      await this.checkForLost();
    },
    /** Reads each permission in `keys` (every one when none are named; the rest say unknown);
     * every one allowed is remembered, to notice if macOS takes it. */
    async grants(keys?: readonly GrantKey[]) {
      const snapshot = await read(keys);
      rememberSeen(snapshot);
      return snapshot.states;
    },
    ask: (key: GrantKey) => askGrant(ports.grants, key),
    async openSettings(key: GrantKey) {
      if (isCoachGrantKey(key) && ports.grants.coach) {
        const snapshot = await read([key]);
        if (snapshot.states[key] !== "granted") {
          await ports.grants.coach(key);
          return;
        }
      }
      await openGrantSettings(ports.grants, key);
    },
    async guide(keys: readonly GrantKey[]) {
      if (ports.grants.guide) {
        await ports.grants.guide(keys);
        return;
      }
      for (const key of keys) await askGrant(ports.grants, key);
    },
    lost: () => lost,
    isFinished: () => state.onboarded,
    /** Remembers onboarding finished and starts Dictate; once only. */
    finish() {
      if (state.onboarded) return;
      remember({ onboarded: true });
      ports.onOnboarded();
    },
    /** On a Mac that finished onboarding: the permissions lost since they were allowed; a lost one
     * stays lost until it is back on or the user lets it go with Not now. Newly lost helper
     * switches and browser Automation targets are confirmed across a second independent read after
     * `CONFIRM_LAPSE_MS` so transient boot or update-relaunch TCC lag never triggers a false
     * takeover. */
    async checkForLost() {
      if (!state.onboarded || ports.grants.platform !== "darwin") return;
      const myCheck = ++checkOrder;
      const first = await read();
      if (myCheck !== checkOrder) return;
      const firstLost = lapsedWithAutomation(state.grantsSeen, state.automationSeen, first);
      const unconfirmed = firstLost.filter(
        (key) =>
          (isHelperSwitch(key) || key === "browser_calls") &&
          !lost.includes(key) &&
          !(
            key === "screen_recording" &&
            screenRecording?.authoritative &&
            !screenRecording.allowed
          ),
      );
      let finalNow = first;
      if (unconfirmed.length > 0) {
        await ports.grants.wait(CONFIRM_LAPSE_MS);
        if (myCheck !== checkOrder) return;
        finalNow = await read();
        if (myCheck !== checkOrder) return;
      }
      const next = lapsedWithAutomation(state.grantsSeen, state.automationSeen, finalNow);
      rememberSeen(finalNow);
      reportLost(next);
    },
    /** Not now on Let Atlas back in: the ones still off are let go, so they aren't told again. */
    async letLostGo() {
      checkOrder += 1;
      const snapshot = await read();
      lost = [];
      const hadBrowserCalls = state.grantsSeen.includes("browser_calls");
      const tracked = state.automationSeen ?? (hadBrowserCalls ? [SYSTEM_EVENTS] : []);
      const keptAutomation = rememberedAutomationAfter(tracked, snapshot.automation);
      const browserLost = browserCallsLapsed(state.grantsSeen, state.automationSeen, snapshot);
      const nonBrowser = rememberedAfter(
        state.grantsSeen.filter((key) => key !== "browser_calls"),
        snapshot.states,
      ).filter((key) => key !== "browser_calls");
      const keepBrowserCalls = browserLost
        ? keptAutomation.length > 0
        : hadBrowserCalls || snapshot.states.browser_calls === "granted";
      const grantsSeen = keepBrowserCalls ? [...nonBrowser, "browser_calls"] : nonBrowser;
      const orderedGrants = GRANT_KEYS.filter((key) => grantsSeen.includes(key));
      const saveAutomation =
        state.automationSeen !== undefined || keptAutomation.length > 0 || browserLost;
      remember({
        grantsSeen: orderedGrants,
        ...(saveAutomation ? { automationSeen: keptAutomation } : {}),
      });
    },
  };
}

/** Serves the window's onboarding and permission calls; call once, at launch. Each answer waits
 * for this computer's state to be read: another program holding the file at launch (Windows)
 * never makes an onboarded computer look new, and a permission read then never writes over the
 * state. Starts Dictate on a computer that already finished onboarding, and checks for lost
 * permissions soon after and whenever the user comes back to the window. */
export function startOnboarding(
  grants: GrantPorts,
  onOnboarded: () => void,
  observations: Pick<Helper, "onScreenRecording" | "onAccessibilityDenied">,
  openedAtLogin = false,
): void {
  const permissionCoach = startPermissionCoach(grants);
  grants.coach = (key) => permissionCoach.start([key]);
  grants.guide = (keys) => permissionCoach.start(keys);
  const ready = readDesktopState().then((saved) =>
    createOnboarding({
      grants,
      state: { read: () => saved, write: (state) => writeDesktopState(state) },
      onOnboarded,
      showLostGrants,
    }),
  );
  const unsubscribeScreen = observations.onScreenRecording(
    (value) => void ready.then((onboarding) => onboarding.observeScreenRecording(value)),
  );
  const unsubscribeAccessibility = observations.onAccessibilityDenied(
    () => void ready.then((onboarding) => onboarding.observeAccessibilityDenied()),
  );
  app.once("will-quit", () => {
    unsubscribeScreen();
    unsubscribeAccessibility();
  });
  answer(grantsEdge, {
    read: async (_event, keys?: readonly GrantKey[]) =>
      (await ready).grants(
        Array.isArray(keys) ? GRANT_KEYS.filter((key) => keys.includes(key)) : undefined,
      ),
    ask: async (_event, key: GrantKey) => (await ready).ask(key),
    openSettings: async (_event, key: GrantKey) => (await ready).openSettings(key),
    guide: async (_event, keys: readonly GrantKey[]) =>
      (await ready).guide(Array.isArray(keys) ? GRANT_KEYS.filter((k) => keys.includes(k)) : []),
    lost: async () => (await ready).lost(),
    letLostGo: async () => (await ready).letLostGo(),
  });
  answer(onboardingEdge, {
    isFinished: async () => (await ready).isFinished(),
    finish: async () => (await ready).finish(),
  });
  void ready.then((onboarding) => {
    let checkedAt = 0;
    const check = () => {
      checkedAt = Date.now();
      void onboarding.checkForLost();
    };
    app.on("browser-window-focus", () => {
      if (Date.now() - checkedAt >= RECHECK_MS) check();
    });
    if (!onboarding.isFinished()) return;
    onOnboarded();
    setTimeout(check, initialLapseDelayMs(openedAtLogin));
  });
}
