// The Screen's picture: noVNC's RFB client on the engine's /screen socket, scaled to fit.
import RFB from "@novnc/novnc";
import type { DialogKind, DownloadItem, MediaOp, TabItem, TabOp } from "./page-frames";
import { macKeysToCloud } from "./mac-keys";

export type { DialogKind, DownloadItem, MediaOp, TabItem, TabOp };

export interface ShownMedia {
  hasMedia: boolean;
  playing: boolean;
  muted: boolean;
}

export interface ShownFileChooser {
  multiple: boolean;
  open: boolean;
}

export interface ShownDialog {
  kind: DialogKind;
  message: string;
  defaultText: string;
  open: boolean;
}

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
  onTabs(listener: (tabs: TabItem[]) => void): void;
  onDialog(listener: (dialog: ShownDialog) => void): void;
  tabAction(action: TabOp, tabId?: string, url?: string): void;
  answerDialog(accept: boolean, text?: string): void;
  find(query: string, forward?: boolean): void;
  zoom(level: number): void;
  onFileChooser(listener: (chooser: ShownFileChooser) => void): void;
  onDownloads(listener: (downloads: DownloadItem[]) => void): void;
  onMedia(listener: (media: ShownMedia) => void): void;
  uploadFile(name: string, data: Uint8Array): void;
  saveDownload(id: string): void;
  mediaAction(action: MediaOp): void;
}

export interface ScreenViewOptions {
  /** Upper bound on the devicePixelRatio requested from the stream. */
  maxScale?: number;
}

export function openScreenView(
  target: HTMLElement,
  url: string,
  protocols: string[],
  _options?: ScreenViewOptions,
): ScreenView {
  const rfb = new RFB(target, url, { wsProtocols: protocols });
  rfb.viewOnly = true;
  rfb.scaleViewport = true;
  rfb.resizeSession = false;
  rfb.qualityLevel = 5;
  rfb.compressionLevel = 7;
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
    onTabs: () => undefined,
    onDialog: () => undefined,
    tabAction: () => undefined,
    answerDialog: () => undefined,
    find: () => undefined,
    zoom: () => undefined,
    onFileChooser: () => undefined,
    onDownloads: () => undefined,
    onMedia: () => undefined,
    uploadFile: () => undefined,
    saveDownload: () => undefined,
    mediaAction: () => undefined,
  };
}
