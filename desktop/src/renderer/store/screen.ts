// The Screen: whether the side pane shows it for the session followed, what the user's cloud
// computer is doing for that session (`computer.update`, the route its browser reaches sites by
// and the stage of its lifecycle included, and where Atlas browses: the cloud computer, or with a
// self-hosted Atlas its own Chrome on the user's computer), and who holds its mouse and keyboard;
// and the user typing in the chat, told to the engine, which may wake the computer ahead. It
// is offered to the side pane when Atlas opens a browser page or native app, which takes it
// only while empty and not closed by the rep in that session; the rep can show it again. The rep
// takes over and hands back here; closing a requested takeover also hands back with its own
// ending. The engine decides whether the selected task can resume.
// A helper job's sign-in shows its own session's computer in the open session's
// pane (`signIn`) until the rep hands it back.
// How each step Atlas asked for there ended (`$endings`: done, skipped, closed) is the engine's,
// told it with each hand back and read for each chat followed (`screen.endings`), so its card
// settles to one line, after a reload too. That read also carries the update the engine last told
// the chat, without its page or task, which stands while nothing newer came: the engine pushes only
// changes, so a chat followed again knows its stage (Sleeping) and a waiting ask shows.
// A window that follows a chat, or reconnects, reads the chat's Screen too (`screen.state`): it
// shows again while the user holds the cloud computer or a website card waits on a page there, and
// its Hand back names the newest card the user chose to send themselves, as it did before the
// reload or an engine restart (`ask`), naming the one hand-over whose Hand back wakes Atlas to
// check its pages.
import { answerOf } from "../api";
import { atom } from "nanostores";
import { createContext, use, useEffect } from "react";
import {
  type BrowserPlace,
  type BrowsingRoute,
  COMPUTER_ACTIVITIES,
  type ComputerLifecycle,
  type ComputerPresence,
  type ComputerState,
  type HeldBy,
  SCREEN_STEPS,
  type ScreenStateResult,
} from "../../contract/generated";
import { type EngineClient, type EventOf, reason } from "../api";
import { SCREEN_ITEM, type SidePane } from "./side-pane";

/** How long the engine counts one presence report:
 * the same one again within it tells it nothing new. */
const PRESENCE_LASTS_MS = 60_000;

/** The tool that hands the Screen to the user; the engine names a step from before its rename by
 * its name now. */
export const asksToTakeOver = (tool: string) =>
  tool === SCREEN_STEPS.takeOver || tool === "browser_ask_user";

export interface ScreenState {
  /** The session whose cloud computer the Screen shows: the open one, or a helper job's while the
   * rep signs in for it. */
  sessionId: string | null;
  taskId: string | null;
  /** The session whose side pane the Screen sits in: the open one. */
  paneSessionId: string | null;
  showing: boolean;
  /** Whether the cloud computer has worked for this session, so the Screen has something. */
  available: boolean;
  /** What it is doing (starting, waiting, using a page, can't wake), and that worded for the rep. */
  computer: ComputerState | null;
  /** The stage of its lifecycle (sleeping, starting, ready, can't be used…), the engine's one
   * declared set (`computer.update`'s `lifecycle`); null until it said anything. */
  lifecycle: ComputerLifecycle | null;
  text: string | null;
  pageTitle: string | null;
  pageUrl: string | null;
  /** How its browser reaches sites now: through the user's Mac or straight from the cloud. */
  route: BrowsingRoute;
  /** Where Atlas browses: its cloud computer, or Atlas's own Chrome on the user's computer (a
   * self-hosted Atlas), which runs hidden and has no screen to draw. The profile's, not the chat's,
   * so following another chat or computer keeps it until the engine says it again. */
  browser: BrowserPlace;
  /** Who holds the cloud computer's mouse and keyboard, as the engine last said (`computer.update`
   * `held_by`); this window's own Take over or Hand back moves it as its answer comes, since the
   * engine's update reaches only a window following that session (not a helper job's sign-in). */
  holder: HeldBy;
  /** The rep took over because Atlas asked: handing back carries the task on. */
  asked: boolean;
  /** The step Atlas asked for that the user is answering (`AskedStep.key`); handing back, by
   * any key, ends it. */
  ask: string | null;
  handedBack: boolean;
  /** Why taking over or handing back didn't go through. */
  problem: string | null;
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
  browser: "cloud_computer",
  holder: "atlas",
  asked: false,
  ask: null,
  handedBack: false,
  problem: null,
};

/** A view of a cloud computer the Screen is drawing (`$drawing`). */
export interface ScreenDrawing {
  sessionId: string | null;
  canvas: HTMLCanvasElement | null;
}

/** How the user gave the cloud computer back: one of three endings. */
export type HandBackEnding = "done" | "skipped" | "closed";

/** A step Atlas asked the user for on the cloud computer, as its card knows it: `key` names it
 * (a chat's `browser_ask_user` call, a helper job's task id, or a website card the user chose to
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
  /** The Screen's view drawing now, if any: whose computer it shows and the canvas it paints
   * (null until drawn, or where nothing paints), so a card's preview mirrors it rather than
   * opening a second stream. */
  $drawing: ReturnType<typeof atom<ScreenDrawing | null>>;
  /** Follow the session now open (its updates; the Screen hides until it browses). */
  follow(sessionId: string | null, placement?: ScreenPlacement): void;
  /** Open the Screen in the pane. It only watches: it never wakes the cloud computer. */
  show(): void;
  /** The user is about to need the open chat's cloud computer (typing in the chat): the engine
   * hears it once its computer worked for the chat, at most once a `PRESENCE_LASTS_MS`, and
   * decides whether to wake it ahead (`computer.presence`). */
  present(intent: ComputerPresence): void;
  close(): void;
  /** Show the cloud computer of `sessionId`, a helper job that asked the rep to sign in, in the open
   * session's pane: taking over is then because Atlas asked. */
  signIn(sessionId: string, taskId?: string): void;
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
}

type ScreenPlacement = "chat" | "standalone";

export function createScreen(engine: EngineClient, pane: SidePane): Screen {
  const $screen = atom<ScreenState>(EMPTY);
  const $endings = atom<Readonly<Record<string, HandBackEnding>>>({});
  const shown = (sessionId: string | null) =>
    pane.of(pane.$pane.get(), sessionId).showing?.kind === "screen";
  const core: ScreenCore = {
    engine,
    pane,
    $screen,
    $endings,
    shown,
    revision: 0,
    heard: 0,
    placeRevision: 0,
    placement: "standalone",
  };
  /** Add how `sessionId`'s asks ended, as the engine keeps them, and the update it last told the
   * chat while the Screen still knows no stage for it (a push since is newer); unread, they wait
   * for the next. */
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
  const listen = () => [
    pane.$pane.listen(onPane),
    engine.onState((state) => {
      if (state !== "open") return;
      readEndings($screen.get().paneSessionId);
      readState(core, $screen.get().paneSessionId);
    }),
    engine.on("computer.update", (event) => {
      if (event.session_id === $screen.get().sessionId) {
        core.heard++;
        if (event.payload.browser) core.placeRevision++;
      }
      computerUpdated(core, event.session_id, event.payload);
    }),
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
        now.asked
      )
        void screen.handBack("closed");
    }
  };
  let stops: (() => void)[] | null = listen();
  // When the engine last heard each presence, by chat and intent.
  const presentAt = new Map<string, number>();
  const screen: Screen = {
    $screen,
    $endings,
    $drawing: atom<ScreenDrawing | null>(null),
    follow: (sessionId, placement = "standalone") => {
      const now = $screen.get();
      core.placement = placement;
      if (now.sessionId !== sessionId || now.paneSessionId !== sessionId) {
        core.revision++;
        $screen.set({
          ...EMPTY,
          browser: now.browser,
          sessionId,
          paneSessionId: sessionId,
          showing: shown(sessionId),
        });
        readEndings(sessionId);
        readState(core, sessionId);
      }
      forgetUnstreamedScreen(core);
    },
    show: () => placeScreen(core, "open"),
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
      const now = $screen.get();
      const paneSessionId = now.paneSessionId;
      if (now.sessionId !== sessionId) {
        $screen.set({
          ...EMPTY,
          browser: now.browser,
          sessionId,
          paneSessionId,
          showing: shown(paneSessionId),
        });
        readPlace(core, sessionId);
      }
      $screen.set({ ...$screen.get(), asked: true, taskId: taskId ?? $screen.get().taskId });
      placeScreen(core, "open");
    },
    takeOver: (asked = false, step) => takeOver(core, asked, step),
    handBack: (ending = "done", step) => handBack(core, ending, step),
    start: () => {
      stops ??= listen();
      $screen.set({ ...$screen.get(), showing: shown($screen.get().paneSessionId) });
    },
    stop: () => {
      for (const stop of stops ?? []) stop();
      stops = null;
    },
  };
  return screen;
}

/** What the Screen's steps share: the engine and pane, its atoms, whether the pane shows the
 * Screen for a session, and the control revision, moved on by each take over, hand back or change
 * of computer so an answer that comes back after a newer one changes nothing. */
interface ScreenCore {
  engine: EngineClient;
  pane: SidePane;
  $screen: ReturnType<typeof atom<ScreenState>>;
  $endings: ReturnType<typeof atom<Readonly<Record<string, HandBackEnding>>>>;
  shown: (sessionId: string | null) => boolean;
  placement: ScreenPlacement;
  revision: number;
  /** A read that went out before a `computer.update` cannot restore old task state. */
  heard: number;
  /** Browser identity outlives a task update. A newer read or explicit browser wins. */
  placeRevision: number;
}

function usesPane(core: ScreenCore): boolean {
  return core.placement === "standalone" || core.$screen.get().browser === "cloud_computer";
}

function placeScreen(core: ScreenCore, intent: "open" | "offer") {
  if (usesPane(core)) core.pane[intent](core.$screen.get().paneSessionId, SCREEN_ITEM);
}

function forgetUnstreamedScreen(core: ScreenCore) {
  if (!usesPane(core)) core.pane.forget(core.$screen.get().paneSessionId, SCREEN_ITEM);
}

const ACTIVITIES: ReadonlySet<ComputerState> = new Set(COMPUTER_ACTIVITIES);

/** Whether `state` says what the ready cloud computer is doing (`COMPUTER_ACTIVITIES`), not a
 * stage of its lifecycle. */
function isActivity(state: ComputerState): state is Exclude<ComputerState, ComputerLifecycle> {
  return ACTIVITIES.has(state);
}

/** The followed cloud computer's news: what it is doing and for which task, offered to the pane
 * once it browses. */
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
  $screen.set({
    ...now,
    available: true,
    computer: state,
    // An engine from before the lifecycle named the stage as the state, else it was ready.
    lifecycle: lifecycle ?? (isActivity(state) ? "ready" : state),
    taskId: task_id ?? now.taskId,
    text,
    pageTitle: page_title ?? (task_id != null ? null : now.pageTitle),
    pageUrl: page_url ?? (task_id != null ? null : now.pageUrl),
    // An engine from before routes browsed from the cloud alone.
    route: route ?? "cloud",
    // An engine from before it never says, and browses on the cloud computer (EMPTY's).
    browser: browser ?? now.browser,
    // The engine's word for the update's task, so a Hand back on any device gives it back here;
    // an engine from before it said leaves it as it was.
    holder: held_by ?? now.holder,
    asked: changedTask ? false : now.asked,
    handedBack: changedTask ? false : now.handedBack,
  });
  forgetUnstreamedScreen(core);
  if (browsing || (state === "ready" && task_id != null)) placeScreen(core, "offer");
}

/** Read `sessionId`'s Screen as the engine knows it (`screen.state`) and take from it what this
 * window missed: what the computer last said, whether the user holds it, for which task, and the
 * card the user sends themselves there, which its Hand back names to wake Atlas. The
 * Screen is offered to the pane only while the user holds it or a website card waits on its page:
 * a chat whose computer nothing waits on opens with the pane shut. A newer task update or press
 * wins for the current page and holder. The full read still identifies the browser when a newer
 * update hasn't named it. */
function readState(core: ScreenCore, sessionId: string | null) {
  if (!sessionId) return;
  const { heard, revision } = core;
  const placeRevision = ++core.placeRevision;
  core.engine.request("screen.state", { session_id: sessionId }).then(
    (read) => {
      const now = core.$screen.get();
      if (now.sessionId !== sessionId || core.placeRevision !== placeRevision) return;
      if (core.heard === heard && core.revision === revision) {
        readBack(core, sessionId, read);
        return;
      }
      const browser = read.browser ?? "cloud_computer";
      if (now.browser === browser) return;
      core.$screen.set({ ...now, browser });
      forgetUnstreamedScreen(core);
      if (now.holder === "user" || (now.computer === "ready" && (now.pageUrl || now.taskId)))
        placeScreen(core, "offer");
    },
    () => undefined,
  );
}

/** Where Atlas browses, read for a computer the Screen turns to without following its chat (a
 * helper's or a meeting's sign-in), which would otherwise draw a stream Atlas's Chrome hasn't got.
 * It is the profile's, so it stands whatever changed since the read went out. */
function readPlace(core: ScreenCore, sessionId: string | null) {
  if (!sessionId) return;
  const placeRevision = ++core.placeRevision;
  core.engine.request("screen.state", { session_id: sessionId }).then(
    ({ browser }) => {
      if (core.placeRevision !== placeRevision || !browser) return;
      core.$screen.set({ ...core.$screen.get(), browser });
      forgetUnstreamedScreen(core);
    },
    () => undefined,
  );
}

function readBack(
  core: ScreenCore,
  sessionId: string,
  { computer, holder, task_id, card_waiting, ask, browser = "cloud_computer" }: ScreenStateResult,
) {
  // What the engine last told the chat, without its page or task, as a push would say it.
  if (computer) computerUpdated(core, sessionId, { ...computer, browser });
  const now = core.$screen.get();
  const held = holder === "rep";
  core.$screen.set({
    ...now,
    available: now.available || held,
    browser,
    taskId: task_id ?? now.taskId,
    // Only the hand-over's yes is taken: a read never takes the Screen from a window holding it.
    holder: held ? "user" : now.holder,
    // A card the user sends themselves: its Hand back, or closing the Screen, names it again.
    ask: ask ?? now.ask,
    asked: now.asked || ask !== null,
  });
  forgetUnstreamedScreen(core);
  if (held || card_waiting) placeScreen(core, "offer");
}

/** Aim the Screen at `step`'s computer, the way `signIn` does, without opening the pane. */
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

async function takeOver(core: ScreenCore, asked: boolean, step?: AskedStep) {
  const { $screen, engine } = core;
  aim(core, step);
  const revision = ++core.revision;
  const now = $screen.get();
  placeScreen(core, "open");
  $screen.set({ ...$screen.get(), available: true, problem: null });
  try {
    const result = await engine
      .once("screen.take_over", {
        session_id: now.sessionId,
        task_id: now.taskId,
      })
      .then(answerOf);
    const after = $screen.get();
    if (revision !== core.revision) return;
    $screen.set({
      ...after,
      holder: "user",
      taskId: result.task_id ?? now.taskId,
      asked: asked || now.asked,
    });
  } catch (error) {
    if (revision !== core.revision) return;
    $screen.set({ ...$screen.get(), problem: reason(error) });
  }
}

async function handBack(core: ScreenCore, ending: HandBackEnding, step?: AskedStep) {
  const { $screen, $endings, engine } = core;
  aim(core, step);
  const revision = ++core.revision;
  const now = $screen.get();
  $screen.set({ ...now, problem: null });
  try {
    const result = await engine
      .once("screen.hand_back", {
        session_id: now.sessionId,
        task_id: now.taskId,
        continue_session: true,
        ending,
        ...(now.ask ? { ask: now.ask } : {}),
      })
      .then(answerOf);
    const after = $screen.get();
    if (now.ask) $endings.set({ ...$endings.get(), [now.ask]: ending });
    if (revision !== core.revision) return;
    // A helper job's sign-in is done: the Screen follows the open session again.
    $screen.set(
      after.sessionId === after.paneSessionId
        ? {
            ...after,
            holder: "atlas",
            asked: false,
            ask: null,
            handedBack: true,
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
    if (revision !== core.revision) return;
    $screen.set({ ...$screen.get(), problem: reason(error) });
  }
}

/** The main window's Screen, for the Session page that shows it. */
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
