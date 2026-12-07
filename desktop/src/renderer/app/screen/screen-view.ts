// The Screen's picture: noVNC's RFB client on the engine's /screen socket, scaled to fit.
import RFB from "@novnc/novnc";
import { macKeysToCloud } from "./mac-keys";

/** Atlas's Chrome's word on itself: whether one runs for the task, and whether it is open in a
 * window of its own too. */
export interface ViewStatus {
  chrome: "live" | "closed";
  window: boolean;
}

/** Text cut short on its way: `typed` of `whole` characters pasted in, or copied out. */
export type Clipped = (way: "pasted" | "copied", typed: number, whole: number) => void;

export interface ScreenView {
  canvas: HTMLCanvasElement | null;
  setViewOnly(viewOnly: boolean): void;
  disconnect(): void;
  onClosed(listener: () => void): void;
  /** The page view's alone; a cloud computer's desktop never calls it. */
  onStatus(listener: (status: ViewStatus) => void): void;
  onClipped(listener: Clipped): void;
}

export function openScreenView(target: HTMLElement, url: string, protocols: string[]): ScreenView {
  const rfb = new RFB(target, url, { wsProtocols: protocols });
  rfb.viewOnly = true;
  rfb.scaleViewport = true;
  rfb.resizeSession = false;
  const clipboard = window.atlas.clipboard;
  const clipped: Clipped[] = [];
  const stopMacKeys =
    window.atlas.platform === "darwin" && clipboard
      ? macKeysToCloud(target, {
          sendKey: (keysym, code, down) => rfb.sendKey(keysym, code, down),
          readClipboard: () => clipboard.readText(),
          takingInput: () => !rfb.viewOnly,
          onPasted: (typed, whole) =>
            clipped.forEach((listener) => listener("pasted", typed, whole)),
        })
      : () => undefined;
  return {
    canvas: target.querySelector("canvas"),
    setViewOnly: (viewOnly) => {
      rfb.viewOnly = viewOnly;
      if (viewOnly) delete target.dataset.keysPass;
      else target.dataset.keysPass = "";
    },
    disconnect: () => {
      delete target.dataset.keysPass;
      stopMacKeys();
      rfb.disconnect();
    },
    onClosed: (listener) => rfb.addEventListener("disconnect", listener),
    onStatus: () => undefined,
    onClipped: (listener) => clipped.push(listener),
  };
}
