// Compose on this computer: its gesture and controller, its own connection to the engine, and
// Atlas's own window, which a press over it hands the words to.
import { currentNeeds } from "../needs";
import type { SocketConnectionState, EngineClient } from "../../shared/engine-client";
import { PLAN_WORDS, type SignInVerdict, isPlanVerdict } from "../../shared/sign-in-verdict";
import { randomUUID } from "node:crypto";
import { app, globalShortcut, net } from "electron";
import { askGrant } from "../grants";
import { systemGrantPorts } from "../permissions";
import { readThisDevice } from "../device/this-device";
import { watchOnline } from "../device/online";
import { answer } from "../answer";
import { composeEdge } from "../../preload/edges/compose";
import type { WindowOutcome } from "../../preload/bridge";
import type { CapsuleWindow } from "../capsule";
import { NOT_SET_UP, OPEN_ATLAS, SIGNED_OUT, UNREACHABLE } from "./capsule-words";
import type { Teaching } from "../listening";
import { readConnection } from "../connection";
import { answersTaught } from "../desktop-state";
import type { Writing } from "../dictate/writing";
import { electronClipboard } from "../dictate";
import type { PasteKey } from "../dictate/deliver";
import { voiceOpener } from "../dictate/voice";
import type { KeyPort } from "../global-key";
import { grantsNow, type Helper } from "../helper";
import { KeyGesture } from "../hotkeys";
import { composeHears, type DictateOnMic } from "../one-mic";
import type { SignInState } from "../sign-in";
import { Beats, beatErrors } from "../beats";
import { onLoggedError } from "../log-file";
import { AtlasWindow } from "./atlas-window";
import { ComposeController } from "./controller";
import { composeConnection, composeEngine, letGo } from "./engine";
import { createPointPicker } from "./point-picker";
import { createCaptureRing } from "./ring-window";
import { KeyShortcut, composeAccelerator } from "../key-shortcut";
import { serveVerifyRun } from "../verify-run";
import {
  chatOf,
  mainWindowFocused,
  mainWindowPage,
  onLongFrame,
  showMainPage,
  showTaskSession,
} from "../windows";

export interface Compose {
  /** The last press lets go of the computer: the Mac locks, sleeps or signs out. */
  letGo(): void;
  gesture: KeyGesture;
  controller: ComposeController;
  shortcut: KeyShortcut;
  connectionState(): SocketConnectionState;
  /** Its connection to the engine, which Glances are sent over too. */
  engine: EngineClient;
  stop(): void;
}

export function startCompose(shared: {
  helper: Helper;
  capsule: CapsuleWindow;
  escape: KeyPort;
  tab: KeyPort;
  door?: KeyPort;
  pasteKey: PasteKey;
  dictate: Pick<DictateOnMic, "busy" | "cancel" | "recovering" | "keepWords"> & {
    writing?: Writing | undefined;
  };
  signIn: SignInState;
  beadAtKeyDown?: () => boolean;
  teach?: Teaching;
}): Compose {
  const client = composeConnection(readConnection);
  const beats = new Beats(client);
  beatErrors({ onError: onLoggedError }, beats.beat, chatOf);
  const stopLongFrames = onLongFrame((detail, from) =>
    beats.beat("desktop.long_frame", chatOf(from), detail),
  );
  shared.signIn.follow(client, readConnection);
  let lastVerdict: SignInVerdict | null = null;
  const stopClientState = client.onState((state) => {
    if (state === "open") lastVerdict = null;
  });
  const checkConnection = () => {
    if (client.state === "open") {
      lastVerdict = null;
      return;
    }
    void shared.signIn.check(readConnection()).then((verdict) => {
      const was = lastVerdict;
      lastVerdict = verdict;
      if (verdict === "signed-in" && was !== "signed-in") client.reachable();
    });
  };
  const firstCheck = setTimeout(checkConnection, 1_000);
  const checks = setInterval(checkConnection, 10_000);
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
    outcome: (event, id: string, outcome: WindowOutcome) =>
      atlasWindow.answered(event.sender, id, outcome),
  });
  const grants = systemGrantPorts(shared.helper);
  const ring = createCaptureRing();
  const pointPicker = createPointPicker(async () => (await shared.helper.frontmost()).app);
  const controller: ComposeController = new ComposeController(
    {
      writing: shared.dictate.writing,
      helper: shared.helper,
      capsule: shared.capsule,
      openVoice: voiceOpener(readConnection, "/voice/compose"),
      engine: composeEngine(client, () => {
        const device = readThisDevice();
        return device.connectors.includes("mac_apps") ||
          device.connectors.includes("mac_screen_control")
          ? device.deviceId
          : null;
      }),
      clipboard: electronClipboard,
      escape: shared.escape,
      tab: shared.tab,
      ring,
      openApprovals: (card) => showMainPage({ section: "approvals", card }),
      openConnectors: () => showMainPage("connectors"),
      openSession: (session) => showTaskSession({ session_id: session }),
      ...(shared.door && { door: shared.door }),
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
      startLatched: () => gesture.startFromMenu(),
      ...(shared.beadAtKeyDown && { beadAtKeyDown: shared.beadAtKeyDown }),
      ...(shared.teach && { teach: shared.teach }),
      accessibilityOn: async () =>
        process.platform !== "darwin" || (await grantsNow([]))?.accessibility === true,
      openSettings: (page) => {
        void askGrant(grants, page === "screen-settings" ? "screen_recording" : "accessibility");
      },
      askMore: answersTaught(),
      newPressId: randomUUID,
      typingOwner: () => shared.dictate.writing?.draftOwner() ?? null,
      pasteKey: shared.pasteKey,
      atlasWindow,
      beat: beats.beat,
      needsNow: currentNeeds,
    },
    pointPicker,
  );
  app.on("browser-window-focus", (_event, win) => {
    if (win.webContents === mainWindowPage()) controller.atlasCameForward();
  });
  serveVerifyRun((words, expectedApp) => controller.said(words, expectedApp), process.argv, {
    show: (view) => shared.capsule.show(view),
    inspect: () => shared.capsule.inspect(),
    pressed: () => shared.capsule.pressed(),
    pressOpen: () => shared.capsule.pressOpen("compose"),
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
    letGo: () => letGo(client),
    stop: () => {
      pointPicker.cancel();
      ring.dispose();
      stopLongFrames();
      stopClientState();
      clearTimeout(firstCheck);
      clearInterval(checks);
      online.stop();
      shortcut.unregister();
      beats.flush();
      client.close();
    },
  };
}
