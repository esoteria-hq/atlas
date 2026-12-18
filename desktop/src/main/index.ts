// App lifecycle: one instance, the main window and the tray, onboarding, the device line, Dictate
// and Compose. Closing the main window only hides it; Quit Atlas quits.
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
  net,
  powerMonitor,
  protocol,
  session,
  shell,
  webContents,
} from "electron";
import { microphoneAllowed } from "./mic-ask";
import { bindCapsule } from "./capsule-actions";
import { CapsuleFront } from "./capsule-front";
import { join } from "node:path";
import { atlasHome } from "./atlas-home";
import { answerClipboard } from "./clipboard-text";
import { clearLogFile, logWindow, startLogFile } from "./log-file";
import { described, keepMainAlive } from "./main-faults";
import { configureMainNetwork, installSystemRootCAs } from "./network";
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
import { emptyBrowserStorage } from "./browser-storage";
import { answerConnection, readConnection, signInServer } from "./connection";
import { NO_DEVICE_LINE, startDeviceLine } from "./device";
import {
  type Glances,
  type MoveEvent,
  answerGlanceHolds,
  forgetGlanceOutbox,
  startGlances,
} from "./glances";
import type { AccountsLine } from "./glances/app-accounts";
import type { GlanceLine } from "./glances/outbox";
import { answerThisDevice, readThisDevice } from "./device/this-device";
import { type Dictate, startDictate } from "./dictate";
import { pasteKeyFor } from "./dictate/deliver";
import type { MeetingController } from "./meetings/controller";
import { forgetMeetings, sendMeetingsBeforeSignOut, startMeetings } from "./meetings";
import { answerFiles } from "./downloads";
import { answerFeedback } from "./feedback";
import { GlobalKey } from "./global-key";
import { borrowKeys } from "./menu-quiet";
import { abortChordFor, type ScreenControlController, startScreenControl } from "./screen-control";
import { alsoOnKey, runningProcesses } from "./key-neighbours";
import { Helper, helperPath, startHelper, windowsPoints } from "./helper";
import { helperUnpacksTo, unpackHelperAt } from "./helper/unpacking";
import { answerPasskey, passkeyPlace } from "./passkey";
import type { KeyEvent, ScreenInputEvent } from "./helper/protocol";
import type { ScreenAbortReason } from "../contract/generated";
import { startAudioSettings } from "./audio-settings";
import { answerKeyWatch, KeyWatch, routeKeyEvent } from "./keys";
import { answerLinks } from "./links";
import { createDeepLinkHandler, registerProtocolClient } from "./deep-link";
import { startOnboarding } from "./onboarding";
import { answerOpenAtLogin, openAtLogin } from "./open-at-login";
import { type GrantPorts, noteHelperSwitchOff, readGrants } from "./grants";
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
import { promptMoveToApplicationsIfNeeded } from "./move-to-applications";
import { refuseDebugging } from "./release-debugging";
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

if (!refuseDebugging() && !packageSmoke()) {
  const log = startLogFile();
  keepMainAlive(process, (line) => console.error(line));
  app.on("web-contents-created", (_event, contents) => logWindow(log, contents));
  guardEveryWindow(() => signInServer());
  // Electron keys its one-instance lock on userData, so a test profile gets a lock of its own.
  if (process.env["ATLAS_HOME"]) app.setPath("userData", join(atlasHome(), "desktop-data"));
  if (app.requestSingleInstanceLock()) startAtlas();
  else app.quit();
}

function startAtlas(): void {
  installSystemRootCAs();
  // Windows names Atlas's notifications, groups its windows on the taskbar and names open at
  // login's value by this id, the one the installer gives its Start-menu shortcut. Unpackaged,
  // Atlas keeps Electron's, and Windows says "Electron".
  const appId = process.platform === "win32" ? installedStamp()?.appId : null;
  if (appId) app.setAppUserModelId(appId);
  app.setPath("crashDumps", join(atlasHome(), "logs", "crash-dumps"));
  crashReporter.start({ uploadToServer: false });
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

  const startup = guardStartup();
  const deepLinks = createDeepLinkHandler({ open: showMainPage, show: showMainWindow });
  app.on("open-url", (event, url) => {
    event.preventDefault();
    deepLinks.handleUrl(url);
  });
  deepLinks.handleArgv(process.argv);
  registerProtocolClient(app, {
    verifyRun: isVerifyRun(),
    customHome: Boolean(process.env["ATLAS_HOME"]),
  });
  const starting = app.whenReady().then(async () => {
    if (await promptMoveToApplicationsIfNeeded()) return;
    configureMainNetwork({
      fetch: (url, init) => net.fetch(url, init),
      resolveProxy: (url) => session.defaultSession.resolveProxy(url),
    });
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
    const selfHosting = answerSelfHosting();
    followWindowSocket(signIn);
    const downloads = () => app.getPath("downloads");
    answerFiles(downloads);
    answerFeedback();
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
    // Said in the log; the next start sets it.
    void login.setDefaultOnce().catch(() => undefined);
    answerOpenAtLogin(login);
    const mainWindow = createMainWindow({ shown: !login.openedAtLogin() });
    startup.watch(mainWindow);
    deepLinks.ready();
    answerClipboard(mainWindow, clipboard);
    const started: { helper?: Helper; glances?: Glances; screenControl?: ScreenControlController } =
      {};
    const deviceLine = startDeviceLine({
      helper: {
        request: (req) =>
          started.helper?.request(req) ?? Promise.resolve({ ok: false, error: "helper_missing" }),
      },
      glancesSwitched: (on) => started.glances?.switched(on),
      screenControl: () => started.screenControl,
      sealedPages,
    }).catch((error: unknown) => {
      console.error(`[device] the device line didn't start: ${String(error)}`);
      return NO_DEVICE_LINE;
    });
    let deviceBusy: () => boolean = () => false;
    void deviceLine.then((line) => {
      deviceBusy = line.busy;
    });
    let keysBusy = () => true;
    let stopKeysWork: () => Promise<void> = async () => undefined;
    const appBusy = () => keysBusy() || deviceBusy();
    const updates = startUpdates(
      mainWindow,
      () => appBusy() || selfHosting.busy(),
      async () => {
        selfHosting.stopAll();
        (await deviceLine).stopWork();
        await stopKeysWork();
      },
    );
    startup.useUpdates(updates);
    const keys = startKeys({
      signIn,
      openedAtLogin: login.openedAtLogin(),
      onUse: () => void deviceLine.then((line) => line.active()),
      moved: (event) => started.glances?.moved(event),
      onScreenAborted: (leaseId, reason) =>
        void deviceLine.then((line) => line.screenAborted(leaseId, reason)),
    });
    started.helper = keys.helper;
    started.screenControl = keys.screenControl;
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
      sendMeetings: sendMeetingsBeforeSignOut,
      forget: {
        glances: async () => {
          started.glances?.stop();
          await forgetGlanceOutbox();
        },
        meetings: forgetMeetings,
        "browser storage": () => emptyBrowserStorage(session.defaultSession),
        log: async () => clearLogFile(),
        "crash reports": () => forgetCrashReports(app.getPath("crashDumps")),
      },
    });
    keysBusy = keys.busy;
    stopKeysWork = keys.stopWork;
    selfHosting.startEngineUpdates(appBusy, deviceLine, keys.engine, signIn, updates);
    linkOpened = () => keys.front?.leaving();
    mainWindow.once("ready-to-show", () => setImmediate(keys.openCapsule));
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
      pointAndChat: keys.pointAndChat,
      record: () =>
        keys.meetings.state.state === "recording"
          ? keys.meetings.stop()
          : keys.meetings.start(null),
      install: updates.install,
      notice: keys.notice,
      needs: needs.menu,
      debugReport,
    };
    // Held until quit: Electron collects a tray nothing references, and its icon vanishes.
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
      flushSpeech();
      keys.stop();
      updates.stop();
      void deviceLine.then((line) => line.stop());
      tray.destroy();
    });
    app.on("activate", showMainWindow);
    app.on("second-instance", (_event, argv) => {
      if (!deepLinks.handleArgv(argv)) showMainWindow();
    });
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

function whenAProcessDies(listener: () => void): () => void {
  const on = (reason: string) => {
    if (reason !== "clean-exit") listener();
  };
  const child = (_e: unknown, d: Electron.Details) => on(d.reason);
  const page = (_e: unknown, _p: unknown, d: Electron.RenderProcessGoneDetails) => on(d.reason);
  app.on("child-process-gone", child);
  app.on("render-process-gone", page);
  return () => {
    app.off("child-process-gone", child);
    app.off("render-process-gone", page);
  };
}

interface VoiceRuntime {
  stop(): void;
  stopWork(): Promise<void>;
  busy(): boolean;
  pressing(): boolean;
  meetings: MeetingController;
  state(): Omit<TrayState, "meeting" | "update">;
  onKeysChange(listener: () => void): () => void;
  dictate(): void;
  compose(): void;
  pointAndChat(): void;
  notice(text: string): void;
  openCapsule(): void;
  helper: Helper;
  screenControl: ScreenControlController;
  front: CapsuleFront | null;
  engine: GlanceLine & AccountsLine & { reachable(): void };
}

function startKeys({
  signIn,
  openedAtLogin,
  onUse,
  moved,
  onScreenAborted,
}: {
  signIn: SignInState;
  openedAtLogin: boolean;
  onUse: () => void;
  moved: (event: MoveEvent) => void;
  onScreenAborted: (leaseId: string, reason: ScreenAbortReason) => void;
}): VoiceRuntime {
  let onKey: (event: KeyEvent) => void = () => undefined;
  let onScreenInput: (event: ScreenInputEvent) => void = () => undefined;
  let interruptKeys = () => {};
  const client = startHelper({
    onKeyEvent: (event) => onKey(event),
    onFocusEvent: moved,
    onScreenInputEvent: (event) => onScreenInput(event),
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
  const door = new GlobalKey("CommandOrControl+J", globalShortcut);
  const screenAbortKey = new GlobalKey(abortChordFor(process.platform), globalShortcut);
  borrowKeys(escape, tab, door, screenAbortKey);
  const screenControl = startScreenControl({
    platform: process.platform,
    capsule,
    chord: screenAbortKey.port(),
    setPhysicalWatch: (on) => void client.request({ cmd: "watch-screen-input", on }),
    sendAborted: onScreenAborted,
  });
  onScreenInput = (event) => screenControl.handlePhysicalInput(event);
  const pasteKey = pasteKeyFor(process.platform);
  const presses = pressesTaught();
  const teaching = (key: Teaching["key"]): Teaching => ({ ...presses, key });
  const dictate = startDictate({
    helper,
    capsule,
    beadAtKeyDown: () => beadAtKeyDown(keyOf(keyChoices.choices, "dictate")),
    teach: teaching(() =>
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
    teach: teaching(() => keyHintOf(keyChoices.choices, "compose", process.platform)),
    escape: escape.port(),
    tab: tab.port(),
    door: door.port(),
    pasteKey,
    dictate: dictate.controller,
    signIn,
  });
  const meetings = startMeetings(capsule, escape.port(), compose.engine);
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
  const grantPorts = systemGrantPorts(helper);
  const keyWatch = startKeyWatch(helper, grantPorts, dictate, keyChoices, keysChanged);
  interruptKeys = () => {
    dictate.gesture.interrupt();
    compose.gesture.interrupt();
  };
  onKey = (event) => {
    if (event.event === "click") moved({ event: "click" });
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

  const front =
    process.platform === "darwin"
      ? new CapsuleFront({
          helper,
          atlasPid: process.pid,
          atlasFocused: () => BrowserWindow.getFocusedWindow() !== null,
        })
      : null;
  bindCapsule(capsule, dictate, compose, meetings, front, helper, () =>
    screenControl.abort("stop_button"),
  );
  pauseOnSleep(dictate, compose, capsule);
  tellOnWake([compose.engine]);
  offerEsoteriaAppsOver(compose.engine);

  // Onboarding's own answer, read once its state could be read, or the user finishing it.
  let onboarded = false;
  void finishKeySetup(
    helper,
    grantPorts,
    openedAtLogin,
    capsule,
    keyChoices,
    keyWatch,
    meetings,
  ).then(() => {
    onboarded = true;
    keysChanged();
  });
  return {
    meetings,
    helper,
    screenControl,
    front,
    engine: compose.engine,
    state: () => ({
      onboarded,
      keysReady: process.platform === "linux" ? true : helper.keysArmed,
      micAllowed: microphoneAllowed(),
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
    pointAndChat: () => {
      onUse();
      void controller.pointStartPressed();
    },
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
    stopWork: async () => {
      dictate.controller.cancel();
      controller.cancel();
      screenControl.abort("disconnect");
      await meetings.stop("quit");
    },
    stop: () => {
      screenControl.abort("disconnect");
      compose.stop();
      client.stop();
    },
  };
}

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

function pauseOnSleep(dictate: Dictate, compose: Compose, capsule: CapsuleWindow): void {
  const pause = () => {
    dictate.controller.cancel();
    compose.controller.cancel();
  };
  powerMonitor.on("suspend", pause);
  powerMonitor.on("lock-screen", pause);
  capsule.onRendererGone = pause;
}

function keyName(choices: KeyChoices, which: KeyName): string {
  return keyNameFor({ key: keyOf(choices, which), platform: process.platform });
}

function startKeyWatch(
  helper: Helper,
  grantPorts: GrantPorts,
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
    refreshPermissions: mac
      ? (error) => {
          if (error === "accessibility_denied") noteHelperSwitchOff(grantPorts, "accessibility");
          else if (error === "input_monitoring_denied")
            noteHelperSwitchOff(grantPorts, "input_monitoring");
          void readGrants(grantPorts, ["accessibility", "input_monitoring"]).catch(() => undefined);
        }
      : undefined,
  });
  answerKeyWatch(watch, setGlobeKeyToDoNothing);
  return watch;
}

function finishKeySetup(
  helper: Helper,
  grantPorts: GrantPorts,
  openedAtLogin: boolean,
  capsule: CapsuleWindow,
  keyChoices: KeyChoicesRunner,
  keyWatch: KeyWatch,
  meetings: MeetingController,
): Promise<void> {
  const onboarded = new Promise<void>((resolve) => {
    startOnboarding(
      grantPorts,
      () => {
        meetings.refresh();
        resolve();
      },
      helper,
      openedAtLogin,
    );
  });
  void onboarded
    .then(() => {
      const held = keyChoices.hold();
      for (const taken of held)
        console.info(
          `[keys] ${keyTaken(taken === "compose" ? "Compose" : "Dictate", keyName(keyChoices.choices, taken))}`,
        );
      return keyWatch.start();
    })
    .catch((error: unknown) => console.error(`[keys] the keys weren't armed: ${described(error)}`));
  return onboarded;
}
