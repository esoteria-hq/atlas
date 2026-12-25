// Dictate on this computer: its gesture and take controller, the voice socket, the clipboard
// fallback.
import { randomUUID } from "node:crypto";
import { type ClipboardBookmark, ClipboardItem, clipboard } from "electron";
import type { CapsuleWindow } from "../capsule";
import { readConnection } from "../connection";
import type { KeyPort } from "../global-key";
import type { Helper } from "../helper";
import type { Teaching } from "../listening";
import { DictateGesture } from "../hotkeys";
import { type ComposeOnMic, dictateHears } from "../one-mic";
import { createElectronClipboard } from "./clipboard";
import type { PasteKey } from "./deliver";
import { Writing } from "./writing";
import { signInOf } from "../whose-sign-in";
import { polishDictation } from "../writing-preferences";
import { TakeController } from "./take";
import { voiceOpener } from "./voice";

export interface Dictate {
  gesture: DictateGesture;
  controller: TakeController;
}

export function startDictate(shared: {
  helper: Helper;
  capsule: CapsuleWindow;
  escape: KeyPort;
  tab?: KeyPort;
  pasteKey: PasteKey;
  compose: Pick<ComposeOnMic, "listeningNow" | "active" | "cancel">;
  beadAtKeyDown?: () => boolean;
  teach?: Teaching;
}): Dictate {
  const controller: TakeController = new TakeController({
    ...(process.platform === "darwin" && {
      writing: new Writing({
        helper: shared.helper,
        capsule: shared.capsule,
        escape: shared.escape,
        ...(shared.tab && { tab: shared.tab }),
        clipboard: electronClipboard,
        polish: polishDictation,
        identity: () => {
          const connection = readConnection();
          return connection?.token ? signInOf(connection) : null;
        },
      }),
    }),
    helper: shared.helper,
    capsule: shared.capsule,
    openVoice: voiceOpener(readConnection),
    connection: readConnection,
    clipboard: electronClipboard,
    escape: shared.escape,
    onTakeEnded: () => gesture.reset(),
    newTakeId: randomUUID,
    pasteKey: shared.pasteKey,
    ...(shared.beadAtKeyDown && { beadAtKeyDown: shared.beadAtKeyDown }),
    ...(shared.teach && { teach: shared.teach }),
  });
  shared.capsule.onShown = (view) => controller.writing?.shown(view);
  shared.capsule.onFree = () => controller.writing?.free();
  const gesture: DictateGesture = new DictateGesture(
    dictateHears(controller, () => gesture, shared.compose),
  );
  return { gesture, controller };
}

export const electronClipboard = createElectronClipboard<Blob | ClipboardBookmark, ClipboardItem>(
  clipboard,
  (data) => new ClipboardItem(data),
);
