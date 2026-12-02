// Compose on this computer: its gesture and controller over the helper and capsule both keys
// share, its own connection to the engine (which carries each press's timings, `../beats.ts`), the system shortcut that holds the key, Esc and Tab,
// Atlas's own window, which a press over it hands the words to (atlas-window.ts), and on a
// verify-atlas run the words said through its bridge call (../verify-run.ts).
import { currentNeeds } from "../needs";
import type { ConnectionState, EngineClient } from "../../shared/engine-client";
import { PLAN_WORDS, isPlanVerdict } from "../../shared/sign-in-verdict";
import { randomUUID } from "node:crypto";
import { app, globalShortcut, net, shell } from "electron";
import { screenSettingsUrl, typingSettingsUrl } from "../grants";
import { watchOnline } from "../device/online";
import { answer } from "../answer";
import { composeEdge } from "../../preload/edges/compose";
import type { HeardOutcome } from "../../preload/bridge";
import type { CapsuleWindow } from "../capsule";
import { NOT_SET_UP, OPEN_ATLAS, SIGNED_OUT, UNREACHABLE } from "./capsule-words";
import type { Teaching } from "../listening";
import { readConnection } from "../connection";
import { answersTaught } from "../desktop-state";
import { electronClipboard } from "../dictate";
import type { PasteKey } from "../dictate/deliver";
import { voiceOpener } from "../dictate/voice";
import type { KeyPort } from "../global-key";
import type { Helper } from "../helper";
import { KeyGesture } from "../hotkeys";
import { composeHears, type DictateOnMic } from "../one-mic";
import type { SignInState } from "../sign-in";
import { Beats, beatErrors } from "../beats";
import { onLoggedError } from "../log-file";
import { AtlasWindow } from "./atlas-window";
import { ComposeController } from "./controller";
import { composeConnection, composeEngine } from "./engine";
import { createCaptureRing } from "./ring-window";
import { KeyShortcut, composeAccelerator } from "../key-shortcut";
import { serveVerifyRun } from "../verify-run";
import {
  chatOf,
  mainWindowFocused,
  mainWindowPage,
  showMainPage,
  showTaskSession,
} from "../windows";

export interface Compose {
  gesture: KeyGesture;
  controller: ComposeController;
  shortcut: KeyShortcut;
  connectionState(): ConnectionState;
  /** Its connection to the engine, which Glances are sent over too. */
  engine: EngineClient;
  stop(): void;
}

export function startCompose(shared: {
  helper: Helper;
  capsule: CapsuleWindow;
  escape: KeyPort;
  tab: KeyPort;
  /** ⌘J for the door (P47). */
  door?: KeyPort;
  pasteKey: PasteKey;
  dictate: Pick<DictateOnMic, "busy" | "cancel" | "recovering">;
  signIn: SignInState;
  beadAtKeyDown?: () => boolean;
  teach?: Teaching;
}): Compose {
  const client = composeConnection(readConnection);
  const beats = new Beats(client);
  // An error the desktop logs reaches the Trace as a beat, its first 4,000 characters, never the
  // whole log: one the main window logged under the chat open in it then, any other under none.
  beatErrors({ onError: onLoggedError }, beats.beat, chatOf);
  // Compose's socket is main's own: its opening and dialling again feed the one connection state
  // the tray and the window read, beside the window's chat socket, and a socket that won't stay
  // open may be a refused sign-in, so it asks.
  shared.signIn.follow(client, readConnection);
  // The server answering its check means Atlas is back: a dial waiting its turn goes now.
  const checkConnection = () => {
    if (client.state !== "open")
      void shared.signIn.check(readConnection()).then((verdict) => {
        if (verdict === "signed-in") client.reachable();
      });
  };
  const firstCheck = setTimeout(checkConnection, 1_000);
  const checks = setInterval(checkConnection, 10_000);
  // So does the network coming back.
  const online = watchOnline({
    isOnline: () => net.isOnline(),
    cameBack: () => client.reachable(),
  });
  const atlasWindow = new AtlasWindow({
    page: mainWindowPage,
    focused: mainWindowFocused,
    newId: randomUUID,
    now: Date.now,
  });
  answer(composeEdge, {
    takesKey: (event, takes: boolean) => atlasWindow.saidTakesKey(event.sender, takes === true),
    taken: (event, id: string) => atlasWindow.took(event.sender, id),
    outcome: (event, id: string, outcome: HeardOutcome) =>
      atlasWindow.answered(event.sender, id, outcome),
  });
  const controller: ComposeController = new ComposeController({
    helper: shared.helper,
    capsule: shared.capsule,
    openVoice: voiceOpener(readConnection, "/voice/compose"),
    engine: composeEngine(client),
    clipboard: electronClipboard,
    escape: shared.escape,
    tab: shared.tab,
    ring: createCaptureRing(),
    openApprovals: (card) => showMainPage({ section: "approvals", card }),
    openConnectors: () => showMainPage("connectors"),
    openSession: (session) => showTaskSession({ session_id: session }),
    door: shared.door,
    refusal: () => {
      if (!readConnection()) return NOT_SET_UP;
      if (shared.signIn.verdict === "signed-out") return SIGNED_OUT;
      const verdict = shared.signIn.verdict;
      if (verdict && isPlanVerdict(verdict)) {
        const words = PLAN_WORDS[verdict];
        return { text: words.compose, ...(words.opensAtlas && { act: OPEN_ATLAS }) };
      }
      return client.state === "open" ? null : UNREACHABLE;
    },
    resetGesture: () => gesture.reset(),
    beadAtKeyDown: shared.beadAtKeyDown,
    teach: shared.teach,
    // The look row's no-window case and its `Allow` (P18): the same pages Settings' This Mac
    // rows open.
    accessibilityOn: async () => (await shared.helper.grants())?.accessibility === true,
    openSettings: (page) =>
      void shell.openExternal(
        page === "screen-settings" ? screenSettingsUrl() : typingSettingsUrl(),
      ),
    askMore: answersTaught(),
    newPressId: randomUUID,
    pasteKey: shared.pasteKey,
    atlasWindow,
    beat: beats.beat,
    needsNow: currentNeeds,
  });
  // Atlas's main window taking focus puts a waiting capsule card away (P-R199 a).
  app.on("browser-window-focus", (_event, win) => {
    if (win.webContents === mainWindowPage()) controller.atlasCameForward();
  });
  serveVerifyRun((words, expectedApp) => controller.said(words, expectedApp), process.argv, {
    show: (view) => shared.capsule.show(view),
    inspect: () => shared.capsule.inspect(),
    pressed: () => shared.capsule.pressed(),
    pressOpen: () => shared.capsule.pressOpen(),
    pressOver: () => shared.capsule.pressOver(),
    pressing: (down) => atlasWindow.pressing(down),
    holds: (on) => atlasWindow.capsuleHolds(on),
  });
  const gesture: KeyGesture = new KeyGesture("compose", composeHears(controller, shared.dictate));
  const shortcut = new KeyShortcut({
    key: "compose",
    shortcuts: globalShortcut,
    accelerator: composeAccelerator(process.platform),
    tapArmed: () => shared.helper.keysArmed,
    now: Date.now,
    onKeyEvent: (event) => gesture.handle(event),
  });
  return {
    gesture,
    controller,
    shortcut,
    connectionState: () => client.state,
    engine: client,
    stop: () => {
      clearTimeout(firstCheck);
      clearInterval(checks);
      online.stop();
      shortcut.unregister();
      client.close();
    },
  };
}
