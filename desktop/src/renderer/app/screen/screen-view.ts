// The Screen's picture: noVNC's RFB client on the engine's /screen socket, scaled to fit.
import RFB from "@novnc/novnc";
import { macKeysToCloud } from "./mac-keys";

export interface ViewStatus {
  chrome: "live" | "closed";
  window: boolean;
}

export type Clipped = (way: "pasted" | "copied", typed: number, whole: number) => void;

export interface ShownPage {
  url: string;
  title: string;
  back: boolean;
  forward: boolean;
}

export type NavAction = "back" | "forward" | "reload" | "go";

export interface ScreenView {
  canvas: HTMLCanvasElement | null;
  setViewOnly(viewOnly: boolean): void;
  disconnect(): void;
  onClosed(listener: () => void): void;
  onStatus(listener: (status: ViewStatus) => void): void;
  onClipped(listener: Clipped): void;
  onPage(listener: (page: ShownPage) => void): void;
  /** The bar's `go` to `url` wasn't sent: an address Atlas's browser doesn't open. */
  onGoRefused(listener: (url: string) => void): void;
  /** The browser bar: back, forward, reload, or go to `url`; only while the user holds it. */
  nav(action: NavAction, url?: string): void;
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
    onPage: () => undefined,
    onGoRefused: () => undefined,
    nav: () => undefined,
  };
}
