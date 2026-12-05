// App lifecycle: one instance, the main window and the tray, onboarding, the device line, and
// Dictate and Compose started once Electron is ready over one helper, one capsule and one Esc
// (their keys armed once onboarding finishes), and the Mac's menu bar and Dock. An installed Atlas
// opens at login, without its window (`open-at-login.ts`). Closing the main window only hides it;
// Quit Atlas (tray or app menu) quits.
import { isDeveloper, serveDeveloper } from "./developer";
import { type AppMenuPorts, appMenuTemplate, ONLY_ON_A_MAC, startMenuBar } from "./app-menu";
import { FIXED_GO } from "../preload/bridge";
import {
  app,
  BrowserWindow,
  clipboard,
  crashReporter,
  globalShortcut,
  Menu,
  powerMonitor,
  protocol,
  screen,
  session,
  shell,
  webContents,
} from "electron";
import { microphoneStatus } from "./mic-ask";
import { bindCapsule } from "./capsule-actions";
import { CapsuleFront } from "./capsule-front";
import { join } from "node:path";
import { atlasHome } from "./atlas-home";
import { answerClipboard } from "./clipboard-text";
import { clearLogFile, logWindow, startLogFile } from "./log-file";
import { keepMainAlive } from "./main-faults";
import { reloadOnNetworkRestart } from "./network-restart";
import { announcer, spokenNotification } from "./announcer";
import { CapsuleWindow } from "./capsule";
import { answerCapsuleRecordings, capsuleRecordings } from "./capsule-recordings";
import { type Compose, startCompose } from "./compose";
import { KeyShortcut, keyTaken } from "./key-shortcut";
import { answerKeyChoices, KeyChoicesRunner } from "./key-choices";
import {
  type KeyChoices,
  type KeyName,
  accelerator,
  beadAtKeyDown,
  keyHintOf,
  keptKeyChoices,
  keyOf,
  keyNameFor,
  systemAccelerator,
} from "../shared/keys";
import { dictateKeysNow } from "../shared/key-health";
import { isVerifyRun, ONLY_ON_A_VERIFY_RUN, serveVerifyMenu } from "./verify-run";
import { answeredAll, tell } from "./answer";
import { alertsEdge } from "../preload/edges/alerts";
import { mainWindowEdge } from "../preload/edges/main-window";
import { keysEdge } from "../preload/edges/keys";
import { answerAccount } from "./account";
import { answerConnection, readConnection } from "./connection";
import { startDeviceLine } from "./device";
import { type Glances, type MoveEvent, answerGlanceHolds, startGlances } from "./glances";
import type { AccountsLine } from "./glances/app-accounts";
import type { GlanceLine } from "./glances/outbox";
import { answerThisDevice, readThisDevice } from "./device/this-device";
import { type Dictate, startDictate } from "./dictate";
import { pasteKeyFor } from "./dictate/deliver";
import type { MeetingController } from "./meetings/controller";
import { startMeetings } from "./meetings";
import { answerFiles } from "./downloads";
import { GlobalKey } from "./global-key";
import { borrowKeys } from "./menu-quiet";
import { alsoOnKey, runningProcesses } from "./key-neighbours";
import { Helper, helperPath, startHelper } from "./helper";
import { helperUnpacksTo, unpackHelperAt } from "./helper/unpacking";
import { answerPasskey, passkeyPlace } from "./passkey";
import type { PixelPoints } from "./helper/commands";
import type { KeyEvent } from "./helper/protocol";
import { startAudioSettings } from "./audio-settings";
import { answerKeyWatch, KeyWatch, routeKeyEvent } from "./keys";
import { answerLinks } from "./links";
import { startOnboarding } from "./onboarding";
import { answerOpenAtLogin, openAtLogin } from "./open-at-login";
import { readGlobeKey, setGlobeKeyToDoNothing, systemGrantPorts } from "./permissions";
import { answerCanvases } from "./canvas-pdf";
import { answerPages, SEALED_SCHEME, SealedPages } from "./sealed-pages";
import { answerSignIn, answerSignOut, SignInState } from "./sign-in";
import { answerSelfHosting, offerEsoteriaAppsOver } from "./self-hosting";
import { answerWhereAtlasRuns } from "./where-atlas-runs";
import { createTray, type TrayPorts, type TrayState, voiceItems } from "./tray";
import { pressesTaught, readKeyChoices, readSounds, writeKeyChoices } from "./desktop-state";
import type { Teaching } from "./listening";
import { packageSmoke } from "./package-smoke";
import { installedStamp, startUpdates } from "./update-runtime";
import { writeStoredOnQuit } from "./stored-on-quit";
import { guardStartup } from "./startup-window";
import { tellOnWake } from "./wake";
import { forgetCrashReports, startCrashReports } from "./crash-reports";
import {
  nativeDialogs,
  outcomeWords,
  type ReportOutcome,
  saveDebugReport,
  type ScriptedAnswers,
  scriptedAnswers,
  scriptedDialogs,
} from "./debug-report";
import { flushSpeech } from "./speech-counts";
import { answerAlerts, taskAlerts } from "./task-alerts";
import { createNeeds } from "./needs";
import { followWindowSocket } from "./window-reach";
import { answerPageCopy } from "./page-copy-files";
import {
  createMainWindow,
  fromMainWindow,
  answerMainWindow,
  mainWindowPage,
  mainWindowFocused,
  sendMenuCommand,
  showMainPage,
  chatOf,
  showMainWindow,
  sendToMainWindow,
  showTaskSession,
} from "./windows";
import { guardEveryWindow } from "./window-guards";

if (!packageSmoke()) {
  // Main's console and every window's warnings and errors, kept on this computer from the start,
  // and any fault nothing in main caught.
  const log = startLogFile();
  keepMainAlive(process, (line) => console.error(line));
  app.on("web-contents-created", (_event, contents) => logWindow(log, contents));
  // Every window's page, the capsule's too: no window opened, no navigating away, only the mic.
  guardEveryWindow();
  // A test run's profile (ATLAS_HOME) keeps its own Chromium data and its own one-instance lock.
  if (process.env["ATLAS_HOME"]) app.setPath("userData", join(atlasHome(), "desktop-data"));
  // A second launch only brings the first one's window forward (`second-instance`): it starts
  // nothing of its own.
  if (app.requestSingleInstanceLock()) startAtlas();
  else app.quit();
}

/** Everything a running Atlas is, from before Electron is ready. */
function startAtlas(): void {
  // Windows names Atlas's notifications, groups its windows on the taskbar and names open at
  // login's value by this id, the one the installer gives its Start-menu shortcut. Unpackaged,
  // Atlas keeps Electron's, and Windows says "Electron".
  const appId = process.platform === "win32" ? installedStamp()?.appId : null;
  if (appId) app.setAppUserModelId(appId);
  keepCrashDumps();
  unpackHelperAt(helperUnpacksTo(process.platform, app.isPackaged, process.resourcesPath));
  // Before ready: a standard scheme, so each sealed page is an origin of its own.
  protocol.registerSchemesAsPrivileged([{ scheme: SEALED_SCHEME, privileges: { standard: true } }]);
  // A GPU or utility process that died is restarted by Chromium; it is only logged.
  app.on("child-process-gone", (_event, { type, reason, exitCode }) => {
    if (reason !== "clean-exit")
      console.warn(`[main] ${type} process died (${reason}, ${exitCode})`);
  });
  reloadOnNetworkRestart(
    app,
    () => webContents.getAllWebContents(),
    (line) => console.warn(line),
  );

  // A start that fails (main throws below, the main window's page won't load, never mounts or
  // keeps dying as it opens) shows the could-not-start window instead of nothing.
  const startup = guardStartup();
  const starting = app.whenReady().then(() => {
    // A press just before a quit (Later on the update card) reaches the disk.
    writeStoredOnQuit({
      beforeQuit: (listener) => app.on("before-quit", listener),
      willQuit: (listener) => app.on("will-quit", listener),
      flush: () => session.defaultSession.flushStorageData(),
    });
    const signIn = new SignInState();
    serveDeveloper();
    const stopCrashReports = startCrashReports({
      dir: app.getPath("crashDumps"),
      server: readConnection,
      onGone: whenAProcessDies,
    });
    // What needs the user, from the main window: the Dock's badge, the menu bar's menu (its icon
    // alone, no number beside it), and an everyday card's keys on its notification (ESO-101).
    const needs = createNeeds({
      act: (act) => sendToMainWindow(alertsEdge.part.onNeedsAct, act),
      openCard: (card) => showMainPage({ section: "approvals", card }),
      openTarget: showTaskSession,
      openNeedsYou: () => showMainPage("approvals"),
    });
    answerAlerts(
      taskAlerts(
        app.getPath("userData"),
        showTaskSession,
        mainWindowFocused,
        needs.keysFor,
        needs.rings,
      ),
      needs,
      mainWindowPage,
    );
    answerConnection();
    answerWhereAtlasRuns();
    answerPageCopy();
    answerSignIn(signIn);
    // Setting Atlas up on this computer: an update never installs over it, and quitting stops it.
    const selfHosting = answerSelfHosting();
    followWindowSocket(signIn);
    const downloads = () => app.getPath("downloads");
    answerFiles(downloads);
    // A link opened from a click on the capsule puts the browser in front: the front stays there.
    let linkOpened = () => {};
    answerLinks((url) => {
      linkOpened();
      return shell.openExternal(url);
    });
    const sealedPages = new SealedPages();
    protocol.handle(SEALED_SCHEME, (request) => sealedPages.respond(request.url));
    answerPages(sealedPages);
    answerCanvases(sealedPages, downloads);
    answerMainWindow();
    const login = openAtLogin({
      items: app,
      platform: process.platform,
      installed: app.isPackaged && !process.env["ATLAS_HOME"],
      argv: process.argv,
    });
    void login.setDefaultOnce().catch(() => {
      // Said in the log; the next start sets it.
    });
    answerOpenAtLogin(login);
    const mainWindow = createMainWindow({ shown: !login.openedAtLogin() });
    startup.watch(mainWindow);
    answerClipboard(mainWindow, clipboard);
    // The Helper starts with the keys, just below; an ask for Apps before then finds none.
    const started: { helper?: Helper; glances?: Glances } = {};
    // Held until quit: a tray nothing references is collected, and its icon vanishes.
    // Null when it couldn't start (a device.json it can't read): Atlas runs on without it.
    const deviceLine = startDeviceLine({
      helper: {
        request: (request) =>
          started.helper
            ? started.helper.request(request)
            : Promise.resolve({ ok: false, error: "helper_missing" }),
      },
      glancesSwitched: (on) => started.glances?.switched(on),
    }).catch((error: unknown) => {
      console.error(`[device] the device line didn't start: ${String(error)}`);
      return null;
    });
    let deviceBusy: () => boolean = () => true;
    void deviceLine.then((line) => {
      deviceBusy = line ? line.busy : () => false;
    });
    let keysBusy = () => true;
    const updates = startUpdates(
      mainWindow,
      () => keysBusy() || deviceBusy() || selfHosting.busy(),
    );
    startup.useUpdates(updates);
    // After the app updated itself, Atlas on this computer is brought to its version, never over
    // Dictate, Compose, a recording or Device work.
    selfHosting.updateEngine(() => keysBusy() || deviceBusy());
    const keys = startKeys({
      signIn,
      onUse: () => void deviceLine.then((line) => line?.active()),
      moved: (event) => started.glances?.moved(event),
    });
    started.helper = keys.helper;
    started.glances = startGlances({
      helper: keys.helper,
      line: keys.engine,
      pressing: keys.pressing,
    });
    answerGlanceHolds();
    answerThisDevice();
    answerPasskey(() => passkeyPlace(helperPath(), readThisDevice().deviceId));
    answerAccount();
    answerSignOut({
      deviceLine,
      updates,
      forget: async () => {
        clearLogFile();
        await forgetCrashReports(app.getPath("crashDumps"));
      },
    });
    keysBusy = keys.busy;
    linkOpened = () => keys.front?.leaving();
    // The capsule's window waits for the main window's first frame; a press before then makes it.
    mainWindow.once("ready-to-show", () => setImmediate(keys.openCapsule));
    // Help, Save a debug report… on a Mac, the tray's item elsewhere. A verify run hands in the
    // answers to its dialogs first (`serveVerifyMenu`), as it can't press a native one's buttons.
    let scripted: { answers: ScriptedAnswers; came: (outcome: ReportOutcome) => void } | null =
      null;
    const debugReport = () => {
      const script = scripted;
      scripted = null;
      void saveDebugReport({
        dialogs: script ? scriptedDialogs(script.answers) : nativeDialogs(),
        server: readConnection(),
        logsDir: join(atlasHome(), "logs"),
        chat: chatOf(mainWindowPage()),
        downloads: app.getPath("downloads"),
        now: new Date(),
        showInFolder: (path) => shell.showItemInFolder(path),
        openExternal: (url) => void shell.openExternal(url),
      }).then((outcome) => script?.came(outcome));
    };
    const trayPorts: TrayPorts = {
      state: () => ({ ...keys.state(), meeting: keys.meetings.state, update: updates.state() }),
      onChange: (listener) => {
        const stopKeys = keys.onKeysChange(listener);
        const stopMeetings = keys.meetings.subscribe(listener);
        const stopUpdates = updates.onState(listener);
        const stopNeeds = needs.onChange(listener);
        const stopReach = signIn.onReach(listener);
        return () => {
          stopKeys();
          stopMeetings();
          stopUpdates();
          stopNeeds();
          stopReach();
        };
      },
      open: (page) => (page ? showMainPage(page) : showMainWindow()),
      dictate: keys.dictate,
      compose: keys.compose,
      record: () =>
        keys.meetings.state.state === "recording"
          ? keys.meetings.stop()
          : keys.meetings.start(null),
      install: updates.install,
      notice: keys.notice,
      needs: needs.menu,
      debugReport,
    };
    const tray = createTray(trayPorts);
    const menuPorts: AppMenuPorts = {
      open: showMainPage,
      command: sendMenuCommand,
      debugReport,
    };
    startMenuBar({
      ...menuPorts,
      developer: isDeveloper,
      voice: () => voiceItems(trayPorts, trayPorts.state()),
      onChange: trayPorts.onChange,
      fromMainWindow,
      needs: needs.menu,
    });
    // A verify run reaches the menu's items through its bridge: the menu bar is the Mac's alone.
    serveVerifyMenu(
      () =>
        Menu.buildFromTemplate(
          appMenuTemplate(
            {
              undo: null,
              redo: null,
              developer: false,
              back: false,
              forward: false,
              voice: [],
              go: FIXED_GO,
            },
            menuPorts,
          ),
        ),
      (given) => {
        const answers = scriptedAnswers(given);
        if (!answers) return null;
        return new Promise<string>((resolve) => {
          scripted = { answers, came: (outcome) => resolve(outcomeWords(outcome)) };
        });
      },
    );
    app.on("will-quit", () => {
      selfHosting.stopAll();
      stopCrashReports();
      // The last second's presses, which the counter's timer would write after the app is gone.
      flushSpeech();
      keys.stop();
      updates.stop();
      void deviceLine.then((line) => line?.stop());
      tray.destroy();
    });
    // The Dock icon, and a second launch, bring the main window forward.
    app.on("activate", showMainWindow);
    app.on("second-instance", showMainWindow);
    // Main has started once the device line has, which answers last (after it reads the
    // computer's name): from here every call the window can make has its answer.
    return deviceLine.then(() =>
      answeredAll(
        [
          ...(isVerifyRun() ? [] : ONLY_ON_A_VERIFY_RUN),
          ...(process.platform === "darwin" ? [] : ONLY_ON_A_MAC),
        ],
        app.isPackaged ? (line) => console.error(line) : undefined,
      ),
    );
  });
  void starting.catch((error: unknown) => {
    console.error(`[main] Atlas couldn't start: ${described(error)}`);
    startup.threw(error);
  });
}

/** Electron's crash reports (minidumps) of every process, kept in this computer's Atlas logs until
 * crash-reports.ts sends them to the user's own Atlas server; Electron itself uploads nothing. */
function keepCrashDumps(): void {
  app.setPath("crashDumps", join(atlasHome(), "logs", "crash-dumps"));
  crashReporter.start({ uploadToServer: false });
}

/** Hears each of Atlas's processes (a window's page, the GPU, a utility) dying other than by
 * exiting cleanly. Returns the stop. */
function whenAProcessDies(listener: () => void): () => void {
  const child = (_event: unknown, { reason }: Electron.Details) => {
    if (reason !== "clean-exit") listener();
  };
  const page = (_event: unknown, _page: unknown, { reason }: Electron.RenderProcessGoneDetails) => {
    if (reason !== "clean-exit") listener();
  };
  app.on("child-process-gone", child);
  app.on("render-process-gone", page);
  return () => {
    app.off("child-process-gone", child);
    app.off("render-process-gone", page);
  };
}

function described(error: unknown): string {
  return error instanceof Error ? (error.stack ?? error.message) : String(error);
}

/** Starts the helper, Dictate and Compose now; their keys are asked for and armed only once
 * onboarding finished, so a first launch asks for nothing before onboarding does. Every key event
 * tells `onUse` the user is using this computer; each focus event and click tells `moved` (Glances). */
interface VoiceRuntime {
  stop(): void;
  busy(): boolean;
  /** Whether a Dictate or Compose press is under way, which a Glance's read must not hold up. */
  pressing(): boolean;
  meetings: MeetingController;
  state(): Omit<TrayState, "meeting" | "update">;
  /** Calls `listener` each time the keys or how they work change; returns how to stop. */
  onKeysChange(listener: () => void): () => void;
  dictate(): void;
  compose(): void;
  notice(text: string): void;
  openCapsule(): void;
  /** The Helper, which Apps drives this computer's apps through too. */
  helper: Helper;
  /** What gives the front back after a click on the capsule (a Mac only). */
  front: CapsuleFront | null;
  /** Compose's connection to the engine, which Glances are sent over and read the user's connected
   * accounts from too. */
  engine: GlanceLine & AccountsLine;
}

function startKeys({
  signIn,
  onUse,
  moved,
}: {
  signIn: SignInState;
  onUse: () => void;
  moved: (event: MoveEvent) => void;
}): VoiceRuntime {
  let onKey: (event: KeyEvent) => void = () => undefined;
  let interruptKeys = () => {};
  const client = startHelper({
    onKeyEvent: (event) => onKey(event),
    onFocusEvent: moved,
    onInterrupted: () => interruptKeys(),
  });
  const helper = new Helper(client, windowsPoints());
  void helper.syncClock();
  const capsule = new CapsuleWindow({
    marks: isVerifyRun(),
    announce: announcer(process.platform, {
      helper: (words) => helper.announce(words),
      mainWindow: (words) => sendToMainWindow(mainWindowEdge.part.onAnnounce, words),
      notification: spokenNotification,
      mainWindowFocused,
      screenReader: () => helper.screenReader(),
    }),
  });
  void readSounds().then((on) => capsule.setSounds(on));
  startAudioSettings(helper, (on) => capsule.setSounds(on));
  answerCapsuleRecordings(capsuleRecordings({ capsule }));
  const escape = new GlobalKey("Escape", globalShortcut);
  const tab = new GlobalKey("Tab", globalShortcut);
  // The capsule's door (FIX-SPEC-PILL P47): held only while an unsettled sheet with a door shows.
  const door = new GlobalKey("CommandOrControl+J", globalShortcut);
  borrowKeys(escape, tab, door);
  const meetings = startMeetings(capsule, escape.port());
  const pasteKey = pasteKeyFor(process.platform);
  // One count for both keys: the gesture taught is the same.
  const presses = pressesTaught();
  // Each key knows the other only at a press, by when both have started.
  const dictate = startDictate({
    helper,
    capsule,
    beadAtKeyDown: () => beadAtKeyDown(keyOf(keyChoices.choices, "dictate")),
    teach: teaching(presses, () =>
      keyHintOf(
        dictateKeysNow(keyChoices.choices, keyWatch.now, process.platform) ?? keyChoices.choices,
        "dictate",
        process.platform,
      ),
    ),
    escape: escape.port(),
    pasteKey,
    compose: {
      get listeningNow() {
        return compose.controller.listeningNow;
      },
      get active() {
        return compose.controller.active;
      },
      cancel: () => compose.controller.cancel(),
    },
  });
  const compose: Compose = startCompose({
    helper,
    capsule,
    beadAtKeyDown: () => beadAtKeyDown(keyOf(keyChoices.choices, "compose")),
    teach: teaching(presses, () => keyHintOf(keyChoices.choices, "compose", process.platform)),
    escape: escape.port(),
    tab: tab.port(),
    door: door.port(),
    pasteKey,
    dictate: dictate.controller,
    signIn,
  });
  const { controller } = compose;
  const keysListeners = new Set<() => void>();
  const keysChanged = () => {
    for (const listener of keysListeners) listener();
  };
  const keyChoices = startKeyChoices(
    helper,
    dictate,
    compose,
    {
      capturing: (on) => keyWatch.capturing(on),
      taken: (keys) => keyWatch.setTaken(keys),
    },
    keysChanged,
  );
  const keyWatch = startKeyWatch(helper, dictate, keyChoices, keysChanged);
  interruptKeys = () => {
    dictate.gesture.interrupt();
    compose.gesture.interrupt();
  };
  const handleKey = keyEventHandler({ onUse, keyChoices, dictate, compose, helper });
  onKey = (event) => {
    if (event.event === "click") moved({ event: "click" });
    handleKey(event);
  };

  const front =
    process.platform === "darwin"
      ? new CapsuleFront({
          helper,
          atlasPid: process.pid,
          atlasFocused: () => BrowserWindow.getFocusedWindow() !== null,
        })
      : null;
  bindCapsule(capsule, dictate, compose, meetings, front);
  pauseOnSleep(dictate, compose, capsule);
  tellOnWake([compose.engine]);
  offerEsoteriaAppsOver(compose.engine);

  // Onboarding's own answer, read once its state could be read, or the user finishing it.
  let onboarded = false;
  void finishKeySetup(helper, capsule, keyChoices, keyWatch, meetings).then(() => {
    onboarded = true;
    keysChanged();
  });
  return {
    meetings,
    helper,
    front,
    engine: compose.engine,
    state: () => ({
      onboarded,
      keysReady: helper.keysArmed,
      micAllowed: microphoneStatus() === "granted",
      connection: compose.connectionState(),
      reach: signIn.reach,
      dictate: dictate.controller.state,
      compose: controller.state,
      keys: keyChoices.choices,
      keysHealth: keyWatch.now,
    }),
    onKeysChange: (listener) => {
      keysListeners.add(listener);
      return () => keysListeners.delete(listener);
    },
    dictate: () => {
      onUse();
      if (dictate.controller.state === "listening") dictate.gesture.finishFromMenu();
      else if (!dictate.controller.busy) dictate.gesture.startFromMenu();
    },
    compose: () => {
      onUse();
      if (controller.state === "listening") compose.gesture.finishFromMenu();
      else compose.gesture.startFromMenu();
    },
    // A menu click is the user asking (P13): its notice opens inside its own press.
    notice: (text) => {
      capsule.pressOpen();
      capsule.show({ kind: "notice", text });
      capsule.pressOver();
    },
    openCapsule: () => void capsule.open(),
    busy: () =>
      dictate.controller.busy ||
      controller.active ||
      ["starting", "recording", "saving"].includes(meetings.state.state),
    pressing: () => dictate.controller.busy || controller.active,
    stop: () => {
      compose.stop();
      client.stop();
    },
  };
}

function keyEventHandler({
  onUse,
  keyChoices,
  dictate,
  compose,
  helper,
}: {
  onUse(): void;
  keyChoices: KeyChoicesRunner;
  dictate: Dictate;
  compose: Compose;
  helper: Helper;
}): (event: KeyEvent) => void {
  return (event) => {
    onUse();
    if (keyChoices.capturing) return;
    routeKeyEvent(
      event,
      {
        dictate: dictate.gesture,
        compose: compose.gesture,
        click: (x, y) => compose.controller.click(x, y),
      },
      helper.points,
      helper,
    );
  };
}

/** The keys the rep chose, applied to both keys and served to every window: read, chosen (null,
 * or why not), pressed anew in Settings while the keys start nothing. */
function startKeyChoices(
  helper: Helper,
  dictate: Dictate,
  compose: Compose,
  keyWatch: { capturing(on: boolean): void; taken(keys: KeyName[]): void },
  onChanged: () => void,
): KeyChoicesRunner {
  const dictateShortcut = new KeyShortcut({
    key: "dictate",
    shortcuts: globalShortcut,
    accelerator: "",
    tapArmed: () => helper.keysArmed,
    now: Date.now,
    onKeyEvent: (event) => dictate.gesture.handle(event),
  });
  const runner = new KeyChoicesRunner({
    platform: process.platform,
    read: () => readKeyChoices(),
    write: (choices) => writeKeyChoices(choices),
    compose: { shortcut: compose.shortcut, gesture: compose.gesture },
    dictate: { shortcut: dictateShortcut, gesture: dictate.gesture },
    arm: (choices) => helper.armKeys(choices),
    tapArmed: () => helper.keysArmed,
    changed: (choices: KeyChoices) => {
      for (const window of BrowserWindow.getAllWindows())
        tell(window.webContents, keysEdge.channels.changed, keptKeyChoices(choices));
      onChanged();
    },
    capturing: (on) => {
      keyWatch.capturing(on);
      void helper.suspendKeys(on);
    },
    taken: keyWatch.taken,
  });
  answerKeyChoices(runner);
  return runner;
}

/** Asleep, locked, or the capsule's renderer gone with the mic, no press goes on. */
function pauseOnSleep(dictate: Dictate, compose: Compose, capsule: CapsuleWindow): void {
  const pause = () => {
    dictate.controller.cancel();
    compose.controller.cancel();
  };
  powerMonitor.on("suspend", pause);
  powerMonitor.on("lock-screen", pause);
  capsule.onRendererGone = pause;
}

/** Windows' helper speaks physical pixels; a Mac's speaks Electron's points already. */
function windowsPoints(): PixelPoints | null {
  if (process.platform !== "win32") return null;
  return {
    point: (point) => screen.screenToDipPoint(point),
    rect: (rect) => screen.screenToDipRect(null, rect),
  };
}

/** A key as this computer names it: the rep's chord on a Mac, Windows' own keys there. */
function keyName(choices: KeyChoices, which: KeyName): string {
  return keyNameFor({ key: keyOf(choices, which), platform: process.platform });
}

/** Whether the keys work, watched once onboarding arms them (keys.ts `KeyWatch`): served to every
 * window, tried again and the globe key set to Do Nothing from Settings. While fn can't be heard,
 * Dictate is on a backup chord a system shortcut holds. */
function startKeyWatch(
  helper: Helper,
  dictate: Dictate,
  keyChoices: KeyChoicesRunner,
  onChanged: () => void,
): KeyWatch {
  const mac = process.platform === "darwin";
  const watch = new KeyWatch({
    helper,
    keys: () => keyChoices.choices,
    backup: new KeyShortcut({
      key: "dictate",
      shortcuts: globalShortcut,
      accelerator: "",
      tapArmed: () => helper.keysArmed,
      now: Date.now,
      onKeyEvent: (event) => dictate.gesture.handle(event),
    }),
    composeAccelerator: () =>
      systemAccelerator({ chord: keyChoices.choices.compose, platform: process.platform }) ?? "",
    globeKeyAlso: readGlobeKey,
    composeAlso: async () =>
      mac && systemAccelerator({ chord: keyChoices.choices.compose, platform: process.platform })
        ? alsoOnKey(accelerator(keyChoices.choices.compose), await runningProcesses())
        : null,
    // macOS lists the app that runs Atlas in Privacy settings: Electron while developing.
    app: app.isPackaged ? "Atlas" : "Electron (which runs Atlas while it's developed)",
    words: () => ({
      dictate: keyName(keyChoices.choices, "dictate"),
      compose: keyName(keyChoices.choices, "compose"),
      platform: process.platform,
    }),
    changed: (health) => {
      for (const window of BrowserWindow.getAllWindows())
        tell(window.webContents, keysEdge.part.onHealth, health);
      onChanged();
    },
    log: (line) => console.warn(`[keys] ${line}`),
  });
  answerKeyWatch(watch, setGlobeKeyToDoNothing);
  return watch;
}

function finishKeySetup(
  helper: Helper,
  capsule: CapsuleWindow,
  keyChoices: KeyChoicesRunner,
  keyWatch: KeyWatch,
  meetings: MeetingController,
): Promise<void> {
  const onboarded = new Promise<void>((resolve) => {
    startOnboarding(
      systemGrantPorts(helper),
      () => {
        meetings.refresh();
        resolve();
      },
      helper,
    );
  });
  // Atlas never asks for a permission on its own at launch: its prompts landed over Let Atlas
  // back in, two at once (live 2026-11-06). The user asks from Let Atlas in, Let Atlas back in
  // or Settings › This Mac.
  void onboarded
    .then(() => {
      const held = keyChoices.hold();
      // A key another app holds is said in Settings › Keys and the menu bar, never by opening the
      // capsule unasked (P13).
      for (const taken of held)
        console.info(
          `[keys] ${keyTaken(taken === "compose" ? "Compose" : "Dictate", keyName(keyChoices.choices, taken))}`,
        );
      return keyWatch.start();
    })
    .catch((error: unknown) => console.error(`[keys] the keys weren't armed: ${described(error)}`));
  return onboarded;
}

/** The gesture taught where it happens (P11), for one key: `presses` is the count both keys share
 * (the gesture is the same), kept in desktop-state.json. */
function teaching(
  presses: ReturnType<typeof pressesTaught>,
  key: () => { how: "Hold" | "Tap"; caps: string[] },
): Teaching {
  return { taught: presses.taught, count: presses.count, key };
}
