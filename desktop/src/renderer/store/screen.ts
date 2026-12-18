// The Screen: whether the side pane shows the session's cloud computer, what it is doing, and who
// holds it.
import { answerOf } from "../api";
import { atom } from "nanostores";
import { createContext, use, useEffect } from "react";
import {
  type BrowserPlace,
  type BrowsingRoute,
  type ComputerLifecycle,
  type ComputerPresence,
  type ComputerState,
  type HeldBy,
  SCREEN_STEPS,
  type ScreenStateResult,
  type ScreenStepEnding,
} from "../../contract/generated";
import { type EngineClient, type EventOf, reason } from "../api";
import { type Cancel, every } from "../lib/timers";
import { SCREEN_ITEM, type SidePane } from "./side-pane";

const PRESENCE_LASTS_MS = 60_000;
const WATCHED_READ_MS = 2_000;

export const asksToTakeOver = (tool: string) => tool === SCREEN_STEPS.takeOver;

export interface ScreenState {
  /** The session whose cloud computer the Screen shows: the open one, or a helper job's while the
   * user signs in for it. */
  sessionId: string | null;
  taskId: string | null;
  /** The session whose side pane the Screen sits in: the open one. */
  paneSessionId: string | null;
  showing: boolean;
  /** Whether the cloud computer has worked for this session, so the Screen has something. */
  available: boolean;
  /** What it is doing, and that worded for the user. */
  computer: ComputerState | null;
  /** The stage of its lifecycle, the engine's one declared set; null until it said anything. */
  lifecycle: ComputerLifecycle | null;
  text: string | null;
  pageTitle: string | null;
  pageUrl: string | null;
  /** How its browser reaches sites now: through the user's Mac or straight from the cloud. */
  route: BrowsingRoute;
  /** Where Atlas browses: its cloud computer, its own hidden Chrome on the user's computer, or
   * nowhere; null until the engine has said. The profile's, not the chat's. */
  browser: BrowserPlace | null;
  /** Who holds the cloud computer's mouse and keyboard, as the engine last said; this window's own
   * Take over or Hand back moves it as its answer comes. */
  holder: HeldBy;
  /** The user took over because Atlas asked: handing back carries the task on. */
  asked: boolean;
  /** The step Atlas asked for that the user is answering (`AskedStep.key`); handing back, by
   * any key, ends it. */
  ask: string | null;
  handedBack: boolean;
  /** Atlas's browser was shown in its own window for the user to watch, Atlas still holding it. */
  watching: boolean;
  /** The user holds Atlas's browser in the window Show opened, not in the pane. */
  inWindow: boolean;
  /** Show is waiting for Atlas's browser's window to open; its keys wait too. */
  opening: boolean;
  /** Whether Atlas's Chrome reported its page live or closed over `/screen`; null until heard. */
  chromeStatus: "live" | "closed" | null;
  /** The tab the user currently has active on the Screen, forwarded on Hand back. */
  activeTabId: string | null;
  /** Take over or Hand back is in flight; its button waits until the engine answers. */
  pending: "takeOver" | "handBack" | null;
  /** Why taking over or handing back didn't go through. */
  problem: string | null;
}

export const UNSAID: BrowserPlace = "cloud_computer";

interface EngineBrowserPlace {
  $place: ReturnType<typeof atom<BrowserPlace | null>>;
  set: (place: BrowserPlace) => void;
}

const BROWSER_PLACES = new WeakMap<EngineClient, EngineBrowserPlace>();

/** The profile's browser place for `engine`, shared across every Screen on it: seeded eagerly via
 * `browser.health` on open, refreshed when `pages.changed` names `"browser"`, and updated whenever
 * a Screen read or `computer.update` reports a place. */
export function browserPlaceOf(engine: EngineClient): EngineBrowserPlace {
  const existing = BROWSER_PLACES.get(engine);
  if (existing) return existing;
  const $place = atom<BrowserPlace | null>(null);
  let reads = 0;
  const readHealth = () => {
    const attempt = ++reads;
    engine.request("browser.health", {}).then(
      (result) => {
        if (attempt !== reads) return;
        if (!result || typeof result !== "object" || !("why" in result)) return;
        $place.set(result.browser ?? UNSAID);
      },
      () => undefined,
    );
  };
  engine.onState((state) => {
    if (state === "open") readHealth();
    else if (state === "closed") {
      reads++;
      $place.set(null);
    }
  });
  engine.onProfileEvent?.("pages.changed", ({ payload: { pages } }) => {
    if (pages.includes("browser")) readHealth();
  });
  if (engine.state === "open") readHealth();
  const shared: EngineBrowserPlace = {
    $place,
    set: (place) => {
      reads++;
      $place.set(place);
    },
  };
  BROWSER_PLACES.set(engine, shared);
  return shared;
}

const EMPTY: ScreenState = {
  sessionId: null,
  taskId: null,
  paneSessionId: null,
  showing: false,
  available: false,
  computer: null,
  lifecycle: null,
  text: null,
  pageTitle: null,
  pageUrl: null,
  route: "cloud",
  browser: null,
  holder: "atlas",
  asked: false,
  ask: null,
  handedBack: false,
  watching: false,
  inWindow: false,
  opening: false,
  chromeStatus: null,
  activeTabId: null,
  pending: null,
  problem: null,
};

/** A view of a cloud computer the Screen is drawing (`$drawing`). */
export interface ScreenDrawing {
  sessionId: string | null;
  canvas: HTMLCanvasElement | null;
}

/** How an asked cloud-computer step ended. */
export type HandBackEnding = ScreenStepEnding;

/** A step Atlas asked the user for on the cloud computer, as its card knows it: `key` names it
 * (a chat's `RequestTakeOver` call, a helper job's task id, or a website card the user chose to
 * send themselves), on `sessionId`'s computer (the followed one when left out) for `taskId`. */
export interface AskedStep {
  key: string;
  sessionId?: string;
  taskId?: string;
}

export interface Screen {
  $screen: ReturnType<typeof atom<ScreenState>>;
  /** How each asked step handed back ended, by its key: the followed chats', as the engine keeps
   * them, and each handed back in this window. */
  $endings: ReturnType<typeof atom<Readonly<Record<string, HandBackEnding>>>>;
  /** The Screen's view drawing now, if any, so a card's preview mirrors it rather than opening a
   * second stream. */
  $drawing: ReturnType<typeof atom<ScreenDrawing | null>>;
  /** Follow the session now open (its updates; the Screen hides until it browses). */
  follow(sessionId: string | null): void;
  /** Open the Screen in the pane. It only watches: it never wakes the cloud computer. */
  show(): void;
  /** The user is about to need the open chat's cloud computer: the engine hears it at most once a
   * `PRESENCE_LASTS_MS` and decides whether to wake it ahead. */
  present(intent: ComputerPresence): void;
  close(): void;
  /**
   * Show the cloud computer of `sessionId`, a helper job that asked the user to sign in, in the
   * open
   * session's pane: taking over is then because Atlas asked. */
  signIn(sessionId: string, taskId?: string): void;
  /** Atlas's browser opens in its own window on the user's computer for them to watch, Atlas
   * still holding it. */
  showBrowser(): Promise<void>;
  /** The user takes the cloud computer; `asked` when Atlas asked them to, for `step` when its card
   * says which (on its own session's computer). */
  takeOver(asked?: boolean, step?: AskedStep): Promise<void>;
  /** Give the cloud computer back to Atlas: `done` (I'm done), `skipped` (the user didn't do the
   * step) or `closed` (they closed the screen without handing back).
   * With `step`, it answers that step, taken over or not, without opening the Screen. */
  handBack(ending?: HandBackEnding, step?: AskedStep): Promise<void>;
  /** Follows the pane and the cloud computer's updates again after `stop` (a card shown again). */
  start(): void;
  stop(): void;
  /** Record whether Atlas's Chrome reported live or closed on the current session's `/screen`. */
  setChromeStatus(status: "live" | "closed" | null): void;
  /** Record the currently active tab id on the Screen so Hand back resumes on that tab. */
  setActiveTab(tabId: string | null): void;
}

export function createScreen(engine: EngineClient, pane: SidePane): Screen {
  const place = browserPlaceOf(engine);
  const $screen = atom<ScreenState>({ ...EMPTY, browser: place.$place.get() });
  const $endings = atom<Readonly<Record<string, HandBackEnding>>>({});
  const shown = (sessionId: string | null) =>
    pane.of(pane.$pane.get(), sessionId).showing?.kind === "screen";
  const core: ScreenCore = {
    engine,
    pane,
    place,
    $screen,
    $endings,
    shown,
    revision: 0,
    controlSeq: 0,
    heard: 0,
    opens: 0,
    openingIn: null,
    inFlight: null,
  };
  const readEndings = (sessionId: string | null) => {
    if (!sessionId) return;
    engine.request("screen.endings", { session_id: sessionId }).then(
      ({ endings, computer }) => {
        $endings.set({
          ...$endings.get(),
          ...Object.fromEntries(endings.map(({ ask, ending }) => [ask, ending])),
        });
        const now = $screen.get();
        if (computer && now.sessionId === sessionId && now.lifecycle === null)
          computerUpdated(core, sessionId, computer);
      },
      () => undefined,
    );
  };
  const readHolderThenEndings = (sessionId: string | null) => {
    readState(core, sessionId);
    readEndings(sessionId);
  };
  let lastTurnState: string | null = null;
  const readIfOpenAsk = (sessionId: string) => {
    const now = $screen.get();
    if (sessionId === now.sessionId && now.ask !== null && !(now.ask in $endings.get()))
      readEndings(sessionId);
  };
  const listen = () => [
    pane.$pane.listen(onPane),
    place.$place.listen((browser) => {
      const now = $screen.get();
      if (browser !== null && now.browser !== browser) $screen.set({ ...now, browser });
    }),
    readWhileWatching(core),
    engine.onState((state) => {
      if (state !== "open") return;
      const now = $screen.get();
      readHolderThenEndings(now.sessionId ?? now.paneSessionId);
    }),
    engine.on("computer.update", (event) => {
      const before = $screen.get();
      if (event.session_id === before.sessionId) core.heard++;
      computerUpdated(core, event.session_id, event.payload);
      const givenBackToAtlas = before.holder === "user" && $screen.get().holder === "atlas";
      if (givenBackToAtlas) readEndings(event.session_id);
    }),
    engine.onProfileEvent?.("turn.state", ({ payload }) => {
      const now = $screen.get();
      if (payload.session_id !== now.sessionId) return;
      const turnState = payload.turn.state;
      const leftWaiting = lastTurnState === "waiting" && turnState !== "waiting";
      lastTurnState = turnState;
      if (
        turnState !== "waiting" &&
        (leftWaiting || (now.ask !== null && !(now.ask in $endings.get())))
      )
        readEndings(payload.session_id);
    }) ?? (() => undefined),
    engine.on("message.sent", (event) => readIfOpenAsk(event.session_id)),
    engine.on("message.complete", (event) => readIfOpenAsk(event.session_id)),
    engine.on("screen.requested", ({ session_id, payload }) => {
      const now = $screen.get();
      if (session_id === now.sessionId)
        $screen.set({ ...now, handedBack: false, ask: payload.tool_call_id });
    }),
    engine.on("tool.complete", (event) => {
      const now = $screen.get();
      if (
        event.session_id === now.sessionId &&
        asksToTakeOver(event.payload.name) &&
        event.payload.ok
      )
        $screen.set({ ...now, handedBack: false, ask: event.payload.tool_call_id });
    }),
  ];
  const onPane = () => {
    const now = $screen.get();
    const showing = shown(now.paneSessionId);
    if (showing !== now.showing) {
      $screen.set({ ...now, showing });
      if (
        !showing &&
        pane.of(pane.$pane.get(), now.paneSessionId).closed &&
        now.holder === "user" &&
        (now.asked || !now.inWindow)
      )
        void screen.handBack("closed");
    }
  };
  let stops: (() => void)[] | null = listen();
  const presentAt = new Map<string, number>();
  const screen: Screen = {
    $screen,
    $endings,
    $drawing: atom<ScreenDrawing | null>(null),
    follow: (sessionId) => {
      const now = $screen.get();
      if (now.sessionId !== sessionId || now.paneSessionId !== sessionId) {
        core.revision++;
        core.controlSeq++;
        core.heard++;
        $screen.set({
          ...EMPTY,
          browser: now.browser ?? place.$place.get(),
          sessionId,
          paneSessionId: sessionId,
          showing: shown(sessionId),
          opening: core.openingIn !== null && core.openingIn === sessionId,
        });
        readHolderThenEndings(sessionId);
      }
    },
    show: () => showScreen(core, $screen.get().paneSessionId),
    present: (intent) => {
      const { sessionId, paneSessionId, available } = $screen.get();
      if (!sessionId || sessionId !== paneSessionId || !available) return;
      const key = `${sessionId} ${intent}`;
      const now = Date.now();
      if (now - (presentAt.get(key) ?? -Infinity) < PRESENCE_LASTS_MS) return;
      presentAt.set(key, now);
      engine.request("computer.presence", { session_id: sessionId, intent }).catch(() => undefined);
    },
    close: () => pane.close($screen.get().paneSessionId),
    signIn: (sessionId, taskId) => {
      core.revision++;
      core.controlSeq++;
      const now = $screen.get();
      const paneSessionId = now.paneSessionId;
      if (now.sessionId !== sessionId) {
        $screen.set({
          ...EMPTY,
          browser: now.browser ?? place.$place.get(),
          sessionId,
          paneSessionId,
          showing: shown(paneSessionId),
        });
        readPlace(core, sessionId);
      }
      $screen.set({ ...$screen.get(), asked: true, taskId: taskId ?? $screen.get().taskId });
      showScreen(core, paneSessionId);
    },
    showBrowser: () => showBrowser(core),
    takeOver: (asked = false, step) => takeOver(core, asked, step),
    handBack: (ending = "done", step) => handBack(core, ending, step),
    start: () => {
      stops ??= listen();
      const now = $screen.get();
      $screen.set({
        ...now,
        showing: shown(now.paneSessionId),
        browser: place.$place.get() ?? now.browser,
      });
    },
    stop: () => {
      for (const stop of stops ?? []) stop();
      stops = null;
    },
    setChromeStatus: (status) => {
      const now = $screen.get();
      if (now.chromeStatus !== status) $screen.set({ ...now, chromeStatus: status });
    },
    setActiveTab: (tabId) => {
      const now = $screen.get();
      if (now.activeTabId !== tabId) $screen.set({ ...now, activeTabId: tabId });
    },
  };
  return screen;
}

interface ScreenCore {
  engine: EngineClient;
  pane: SidePane;
  place: EngineBrowserPlace;
  $screen: ReturnType<typeof atom<ScreenState>>;
  $endings: ReturnType<typeof atom<Readonly<Record<string, HandBackEnding>>>>;
  shown: (sessionId: string | null) => boolean;
  revision: number;
  controlSeq: number;
  /** Counts the Shows and Take overs begun: only the latest clears `opening` as it answers. */
  opens: number;
  /** The chat whose browser the latest Show or Take over is opening, so coming back to it says
   * Opening again. */
  openingIn: string | null;
  heard: number;
  inFlight: "takeOver" | "handBack" | null;
}

function showScreen(core: ScreenCore, sessionId: string | null, how: "open" | "offer" = "open") {
  if (core.$screen.get().browser !== "none") core.pane[how](sessionId, SCREEN_ITEM);
}

function computerUpdated(
  core: ScreenCore,
  sessionId: string,
  update: EventOf<"computer.update">["payload"],
) {
  const { $screen } = core;
  const now = $screen.get();
  if (sessionId !== now.sessionId) return;
  const { state, text, page_title, page_url, task_id, route, held_by, lifecycle, browser } = update;
  const changedTask = task_id != null && task_id !== now.taskId;
  if (changedTask) core.revision++;
  const browsing = state === "ready" && page_url !== null;
  const place = browser ?? UNSAID;
  core.place.set(place);
  const givenBackToAtlas = now.holder === "user" && held_by === "atlas";
  $screen.set({
    ...now,
    problem: givenBackToAtlas ? null : now.problem,
    available: true,
    computer: state,
    lifecycle,
    taskId: task_id ?? now.taskId,
    text,
    pageTitle: page_title ?? (changedTask ? null : now.pageTitle),
    pageUrl: page_url ?? (changedTask ? null : now.pageUrl),
    route,
    browser: place,
    holder: held_by,
    asked: changedTask ? false : now.asked,
    handedBack: changedTask ? false : now.handedBack,
    watching: changedTask || held_by === "user" ? false : now.watching,
    inWindow: !changedTask && held_by === "user" && (now.inWindow || now.watching),
  });
  if (
    (place === "cloud_computer" || place === "atlas_chrome") &&
    (browsing || (state === "ready" && task_id != null))
  )
    core.pane.offer(now.paneSessionId, SCREEN_ITEM);
}

function readState(core: ScreenCore, sessionId: string | null) {
  if (!sessionId) return;
  const { heard, revision } = core;
  const { sessionId: following, taskId } = core.$screen.get();
  const task = following === sessionId && taskId ? { task_id: taskId } : {};
  core.engine.request("screen.state", { session_id: sessionId, ...task }).then(
    (read) => {
      const now = core.$screen.get();
      if (core.heard !== heard || core.revision !== revision || now.sessionId !== sessionId) return;
      readBack(core, sessionId, read);
    },
    () => undefined,
  );
}

/** While Atlas's browser is shown for the user to watch, its chat's Screen is read every
 * `WATCHED_READ_MS`, so the pane hears the user closed the window. */
function readWhileWatching(core: ScreenCore): Cancel {
  let reads: Cancel | null = null;
  const follow = ({ watching }: ScreenState) => {
    if (watching && !reads)
      reads = every(WATCHED_READ_MS, () => {
        if (core.inFlight === null) readState(core, core.$screen.get().sessionId);
      });
    if (!watching && reads) {
      reads();
      reads = null;
    }
  };
  const stop = core.$screen.listen(follow);
  return () => {
    stop();
    reads?.();
  };
}

function readPlace(core: ScreenCore, sessionId: string | null) {
  if (!sessionId) return;
  core.engine.request("screen.state", { session_id: sessionId }).then(
    ({ browser }) => {
      const resolved = browser ?? UNSAID;
      core.place.set(resolved);
      core.$screen.set({ ...core.$screen.get(), browser: resolved });
    },
    () => undefined,
  );
}

function readBack(
  core: ScreenCore,
  sessionId: string,
  { computer, holder, task_id, card_waiting, ask, browser, shown }: ScreenStateResult,
) {
  if (computer) computerUpdated(core, sessionId, computer);
  const now = core.$screen.get();
  const held = holder === "rep";
  const resolved = browser ?? UNSAID;
  core.place.set(resolved);
  core.$screen.set({
    ...now,
    available: now.available || held || !!card_waiting,
    browser: resolved,
    watching: !held && !!shown,
    inWindow: held && !!shown,
    taskId: task_id ?? now.taskId,
    holder: held ? "user" : "atlas",
    ask: ask ?? now.ask,
    asked: now.asked || ask !== null,
  });
  if (held || card_waiting) showScreen(core, now.paneSessionId, "offer");
}

function aim(core: ScreenCore, step?: AskedStep) {
  if (!step) return;
  const { $screen } = core;
  const now = $screen.get();
  const sessionId = step.sessionId ?? now.sessionId;
  if (now.sessionId !== sessionId) {
    core.revision++;
    $screen.set({
      ...EMPTY,
      browser: now.browser,
      sessionId,
      paneSessionId: now.paneSessionId,
      showing: core.shown(now.paneSessionId),
    });
    readPlace(core, sessionId);
  }
  const aimed = $screen.get();
  $screen.set({ ...aimed, ask: step.key, taskId: step.taskId ?? aimed.taskId });
}

async function showBrowser(core: ScreenCore) {
  const { $screen, engine } = core;
  if ($screen.get().opening) return;
  core.revision++;
  core.controlSeq++;
  core.heard++;
  const opened = ++core.opens;
  const now = $screen.get();
  core.openingIn = now.sessionId;
  $screen.set({ ...now, problem: null, opening: true });
  const stillThere = () => $screen.get().sessionId === now.sessionId;
  try {
    const result = await engine
      .once("screen.show", { session_id: now.sessionId, task_id: now.taskId })
      .then(answerOf);
    if (!stillThere()) return;
    core.revision++;
    $screen.set({
      ...$screen.get(),
      holder: result.holder === "rep" ? "user" : "atlas",
      watching: result.holder !== "rep",
      inWindow: result.holder === "rep",
    });
  } catch (error) {
    if (!stillThere()) return;
    $screen.set({ ...$screen.get(), problem: reason(error) });
  } finally {
    doneOpening(core, opened);
  }
}

function doneOpening(core: ScreenCore, opened: number) {
  if (core.opens !== opened) return;
  const openedIn = core.openingIn;
  core.openingIn = null;
  const now = core.$screen.get();
  if (now.opening && now.sessionId === openedIn) core.$screen.set({ ...now, opening: false });
}

async function takeOver(core: ScreenCore, asked: boolean, step?: AskedStep) {
  const { $screen, engine } = core;
  if ($screen.get().opening || core.inFlight !== null) return;
  core.inFlight = "takeOver";
  aim(core, step);
  core.revision++;
  core.heard++;
  const controlSeq = ++core.controlSeq;
  const now = $screen.get();
  showScreen(core, now.paneSessionId);
  $screen.set({ ...$screen.get(), available: true, problem: null, pending: "takeOver" });
  try {
    const result = await engine
      .once("screen.take_over", {
        session_id: now.sessionId,
        task_id: now.taskId,
      })
      .then(answerOf);
    const after = $screen.get();
    if (controlSeq !== core.controlSeq || after.sessionId !== now.sessionId) return;
    core.heard++;
    $screen.set({
      ...after,
      holder: "user",
      watching: false,
      inWindow: after.inWindow || now.watching,
      taskId: result.task_id ?? after.taskId,
      asked: asked || after.asked,
      pending: null,
    });
  } catch (error) {
    const after = $screen.get();
    if (controlSeq !== core.controlSeq || after.sessionId !== now.sessionId) return;
    $screen.set({ ...after, problem: reason(error), pending: null });
  } finally {
    if (core.inFlight === "takeOver") core.inFlight = null;
    const after = $screen.get();
    if (controlSeq === core.controlSeq && after.pending === "takeOver")
      $screen.set({ ...after, pending: null });
  }
}

async function handBack(core: ScreenCore, ending: HandBackEnding, step?: AskedStep) {
  const { $screen, $endings, engine } = core;
  if (core.inFlight !== null && !step) return;
  core.inFlight = "handBack";
  aim(core, step);
  core.revision++;
  core.heard++;
  const controlSeq = ++core.controlSeq;
  const now = $screen.get();
  $screen.set({ ...now, problem: null, pending: "handBack" });
  try {
    const result = await engine
      .once("screen.hand_back", {
        session_id: now.sessionId,
        task_id: now.taskId,
        continue_session: true,
        ending,
        ...(now.ask ? { ask: now.ask } : {}),
        ...(now.activeTabId ? { active_tab_id: now.activeTabId } : {}),
      })
      .then(answerOf);
    const after = $screen.get();
    if (now.ask) $endings.set({ ...$endings.get(), [now.ask]: ending });
    if (controlSeq !== core.controlSeq) return;
    core.heard++;
    $screen.set(
      after.sessionId === after.paneSessionId
        ? {
            ...after,
            holder: "atlas",
            asked: false,
            ask: null,
            handedBack: true,
            watching: false,
            inWindow: false,
            pending: null,
            problem:
              result.continuation === "refused"
                ? "Control returned, but this task could not resume. Open its task details."
                : null,
          }
        : {
            ...EMPTY,
            browser: after.browser,
            sessionId: after.paneSessionId,
            paneSessionId: after.paneSessionId,
            showing: core.shown(after.paneSessionId),
          },
    );
  } catch (error) {
    const after = $screen.get();
    if (controlSeq !== core.controlSeq) return;
    $screen.set({ ...after, problem: reason(error), pending: null });
  } finally {
    if (core.inFlight === "handBack") core.inFlight = null;
    const after = $screen.get();
    if (controlSeq === core.controlSeq && after.pending === "handBack")
      $screen.set({ ...after, pending: null });
  }
}

export const ScreenContext = createContext<Screen | null>(null);

export function useScreenStore(): Screen {
  const screen = use(ScreenContext);
  if (!screen) throw new Error("useScreenStore outside the main window");
  return screen;
}

/** Calls `heard` each time the window learns how an ask ended: a Hand back here, or the endings
 * read for a chat it follows. */
export function useEachEnding(heard: () => void): void {
  const { $endings } = useScreenStore();
  useEffect(() => $endings.listen(heard), [$endings, heard]);
}
