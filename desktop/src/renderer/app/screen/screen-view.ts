// The Screen's picture: noVNC's RFB client on the engine's /screen socket, scaled to fit.
import RFB from "@novnc/novnc";
import { macKeysToCloud } from "./mac-keys";

export interface ScreenView {
  canvas: HTMLCanvasElement | null;
  setViewOnly(viewOnly: boolean): void;
  disconnect(): void;
  onClosed(listener: () => void): void;
  onPasted(listener: (typed: number, whole: number) => void): void;
}

export function openScreenView(target: HTMLElement, url: string, protocols: string[]): ScreenView {
  const rfb = new RFB(target, url, { wsProtocols: protocols });
  rfb.viewOnly = true;
  rfb.scaleViewport = true;
  rfb.resizeSession = false;
  const clipboard = window.atlas.clipboard;
  const pasted: ((typed: number, whole: number) => void)[] = [];
  const stopMacKeys =
    window.atlas.platform === "darwin" && clipboard
      ? macKeysToCloud(target, {
          sendKey: (keysym, code, down) => rfb.sendKey(keysym, code, down),
          readClipboard: () => clipboard.readText(),
          takingInput: () => !rfb.viewOnly,
          onPasted: (typed, whole) => pasted.forEach((listener) => listener(typed, whole)),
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
    onPasted: (listener) => pasted.push(listener),
  };
}
