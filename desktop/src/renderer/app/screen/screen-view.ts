// The Screen's picture: noVNC's RFB client on the engine's /screen socket, drawing the user's
// cloud computer into `target`, scaled to fit. View-only until the user takes over (and the cloud
// computer drops their input till then anyway); on a Mac, ⌘ shortcuts then reach it as Ctrl and
// ⌘V types the Mac's clipboard text (`mac-keys.ts`), saying when a long one was cut short.
import RFB from "@novnc/novnc";
import { macKeysToCloud } from "./mac-keys";

export interface ScreenView {
  /** What the view paints, for a card's preview to mirror; null where nothing paints. */
  canvas: HTMLCanvasElement | null;
  /** True while Atlas holds control: the rep's mouse and keys go nowhere. */
  setViewOnly(viewOnly: boolean): void;
  disconnect(): void;
  /** Called once the socket closes, for whatever reason. */
  onClosed(listener: () => void): void;
  /** Called after each ⌘V in Take over with how many of the clipboard's characters it typed. */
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
      // Taken over, every key goes to the cloud computer, held ones too, on every platform: the
      // fresh-press guard (components/fresh-press-guard.ts) lets keys inside it pass; only then
      // (F9), never while the Screen only shows.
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
