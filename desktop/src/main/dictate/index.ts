// Dictate on this computer: its gesture and take controller over the helper and capsule both keys
// share, the voice socket, and the clipboard typing falls back on.
import { randomUUID } from "node:crypto";
import { type ClipboardBookmark, ClipboardItem, clipboard } from "electron";
import type { CapsuleWindow } from "../capsule";
import { readConnection } from "../connection";
import type { KeyPort } from "../global-key";
import type { Helper } from "../helper";
import type { Teaching } from "../listening";
import { DictateGesture } from "../hotkeys";
import { type ComposeOnMic, dictateHears } from "../one-mic";
import type { PasteKey } from "./deliver";
import { type ClipboardPort, TakeController } from "./take";
import { voiceOpener } from "./voice";

export interface Dictate {
  gesture: DictateGesture;
  controller: TakeController;
}

/** `compose`: what Dictate knows of Compose, which shares its microphone (../one-mic.ts). */
export function startDictate(shared: {
  helper: Helper;
  capsule: CapsuleWindow;
  escape: KeyPort;
  pasteKey: PasteKey;
  compose: Pick<ComposeOnMic, "listeningNow" | "active" | "cancel">;
  beadAtKeyDown?: () => boolean;
  teach?: Teaching;
}): Dictate {
  const controller: TakeController = new TakeController({
    helper: shared.helper,
    capsule: shared.capsule,
    openVoice: voiceOpener(readConnection),
    connection: readConnection,
    clipboard: electronClipboard,
    escape: shared.escape,
    onTakeEnded: () => gesture.reset(),
    newTakeId: randomUUID,
    pasteKey: shared.pasteKey,
    beadAtKeyDown: shared.beadAtKeyDown,
    teach: shared.teach,
  });
  const gesture: DictateGesture = new DictateGesture(
    dictateHears(controller, () => gesture, shared.compose),
  );
  return { gesture, controller };
}

/** Every format the rep had copied, read in full now: a lazy item would read our text back. */
type ClipboardSnapshot = ClipboardItem[];

export const electronClipboard: ClipboardPort<ClipboardSnapshot> = {
  snapshot: async () => {
    const items = await clipboard.read();
    return Promise.all(
      items.map(async (item) => {
        const data: Record<string, Blob | ClipboardBookmark> = {};
        for (const type of item.types) data[type] = await item.getType(type);
        return new ClipboardItem(data);
      }),
    );
  },
  readText: () => clipboard.readText(),
  writeText: (text) => clipboard.writeText(text),
  restore: async (saved) => {
    if (saved.length > 0) await clipboard.write(saved);
    else clipboard.clear();
  },
};
