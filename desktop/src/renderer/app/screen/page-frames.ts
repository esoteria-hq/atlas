// The Screen's page messages, encoded and decoded: Atlas's Chrome's page from the service and the
// user's input back. The layout is in
// docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md and pinned,
// with the service's page_screen_frames.py, by cloud_computer/tests/page_screen_frames.json.

export const MAX_HEADER = 1024 * 1024;
/** The most UTF-16 code units (a string's length) a `text` or `copied` carries. */
export const MAX_TEXT = 256 * 1024;
/** The longest address, in UTF-16 code units, a `nav` carries. */
export const MAX_URL = 8192;
const MAX_JPEG = 8 * 1024 * 1024;
const MAX_PNG = 16 * 1024 * 1024;
export const MAX_FILE_BYTES = 16 * 1024 * 1024;
const MAX_DOWNLOADS = 32;
const MAX_SIDE = 16_384;
const MAX_SCALE = 16;
const MAX_COUNT = 2 ** 31 - 1;

export const ALT = 1;
export const CTRL = 2;
export const META = 4;
export const SHIFT = 8;
const MODIFIERS = ALT | CTRL | META | SHIFT;

export type Keys = "mac" | "pc";
export type TabOp = "switch" | "new" | "close";
export type DialogKind = "alert" | "confirm" | "prompt" | "beforeunload";
export type MediaOp = "toggle_mute" | "toggle_play";
export type DownloadState = "progressing" | "completed" | "failed" | "unknown";
export interface DownloadItem {
  id: string;
  name: string;
  state: DownloadState;
  received: number;
  total: number;
}
export const CURSORS = [
  "default",
  "pointer",
  "text",
  "move",
  "grab",
  "grabbing",
  "not-allowed",
  "wait",
  "progress",
  "crosshair",
  "help",
  "zoom-in",
  "zoom-out",
  "col-resize",
  "row-resize",
  "ew-resize",
  "ns-resize",
  "nesw-resize",
  "nwse-resize",
  "all-scroll",
  "copy",
  "alias",
  "cell",
  "context-menu",
  "vertical-text",
  "none",
] as const;
export type CursorName = (typeof CURSORS)[number];
export interface TabItem {
  id: string;
  url: string;
  title: string;
  active: boolean;
}
const MAX_TABS = 64;

/**
 * `frame`: a picture of the page in front, a JPEG in the page's own shape; `seq` rises with each
 * frame. `status`: whether a Chrome runs for the task (`closed`: none now; frames start again when
 * one does) and whether it is open in a window of its own too. `copied`: the page's selection,
 * answering a `copy`. `page`: the address, title and history of the tab shown, on connect and on
 * change.
 * `go_refused`: a `nav` `go` to `url` wasn't sent to the page, an address Atlas's browser doesn't
 * open (one on this computer or its network); the page stays.
 */
export type ToViewer =
  | { type: "frame"; seq: number; jpeg: Uint8Array }
  | { type: "status"; chrome: "live" | "closed"; window: boolean }
  | { type: "copied"; text: string }
  | { type: "page"; url: string; title: string; back: boolean; forward: boolean }
  | { type: "go_refused"; url: string }
  | { type: "tabs"; tabs: TabItem[] }
  | { type: "dialog"; kind: DialogKind; message: string; defaultText: string; open: boolean }
  | { type: "crisp_frame"; seq: number; png: Uint8Array }
  | { type: "cursor"; cursor: CursorName }
  | { type: "file_chooser"; multiple: boolean; open: boolean }
  | { type: "downloads"; downloads: DownloadItem[] }
  | { type: "download_data"; id: string; name: string; data: Uint8Array }
  | { type: "media"; hasMedia: boolean; playing: boolean; muted: boolean };

/**
 * `view`: the drawing area in CSS pixels, the pixel ratio and the user's keys, first and on every
 * resize. `pointer`: where on frame `seq`'s picture, 0 to 1 from its top left; `dx`, `dy` a
 * wheel's deltas in CSS pixels, 0 otherwise. `key`: a key as the DOM saw it; text an input method
 * composes goes as `text`, which is inserted at the page's caret, as a paste is. `copy`: copy the
 * selection out; `cut` deletes it after. `nav`: the browser bar's back, forward, reload, or `go`
 * to `url` (empty for the others).
 */
export type FromViewer =
  | { type: "view"; width: number; height: number; scale: number; keys: Keys }
  | {
      type: "pointer";
      seq: number;
      x: number;
      y: number;
      action: "down" | "up" | "move" | "wheel";
      button: "left" | "middle" | "right" | "none";
      clicks: number;
      modifiers: number;
      dx: number;
      dy: number;
    }
  | {
      type: "key";
      action: "down" | "up";
      key: string;
      code: string;
      keyCode: number;
      modifiers: number;
      repeat: boolean;
      location: number;
    }
  | { type: "text"; text: string }
  | { type: "copy"; cut: boolean }
  | { type: "nav"; action: NavAction; url: string }
  | { type: "tab"; action: TabOp; tabId: string; url: string }
  | { type: "dialog_answer"; accept: boolean; text: string }
  | { type: "find"; query: string; forward: boolean }
  | { type: "zoom"; level: number }
  | { type: "file_upload"; name: string; data: Uint8Array }
  | { type: "download_get"; id: string }
  | { type: "media_action"; action: MediaOp };

export type NavAction = "back" | "forward" | "reload" | "go";

export class FrameRefused extends Error {}

type Header = Record<string, unknown>;
type Parse<M> = (header: Header, body: Uint8Array) => M;

const HEAD = 5;
const NO_BODY = new Uint8Array(0);
const UTF8 = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

/** The bytes of a message the desktop sends; throws FrameRefused for one the service refuses. */
export function encode(message: FromViewer): Uint8Array<ArrayBuffer> {
  const [kind, parse] = FROM_VIEWER[message.type];
  const body = message.type === "file_upload" ? message.data : NO_BODY;
  const checked: Header = { ...parse(message, body) };
  delete checked.type;
  if (message.type === "file_upload") delete checked.data;
  const raw = new TextEncoder().encode(JSON.stringify(checked));
  if (raw.length > MAX_HEADER)
    throw new FrameRefused(`a header carries at most ${MAX_HEADER} bytes`);
  const out = new Uint8Array(HEAD + raw.length + body.length);
  out[0] = kind;
  new DataView(out.buffer).setUint32(1, raw.length);
  out.set(raw, HEAD);
  if (body.length > 0) out.set(body, HEAD + raw.length);
  return out;
}

/** What the service sent; null for a kind this desktop doesn't know. Throws FrameRefused. */
export function decode(data: ArrayBuffer | Uint8Array): ToViewer | null {
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  if (bytes.length < HEAD) throw new FrameRefused("shorter than a message's head");
  const head = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const kind = head.getUint8(0);
  const length = head.getUint32(1);
  if (length === 0 || length > MAX_HEADER || length > bytes.length - HEAD) {
    throw new FrameRefused("the header's length doesn't fit the message");
  }
  const header = headerOf(bytes.subarray(HEAD, HEAD + length));
  if (kind < 0x01 || kind > 0x3f) throw new FrameRefused(`kind ${kind} doesn't go to the viewer`);
  const parse = TO_VIEWER.get(kind);
  return parse ? parse(header, bytes.subarray(HEAD + length)) : null;
}

function headerOf(raw: Uint8Array): Header {
  let header: unknown;
  try {
    header = JSON.parse(UTF8.decode(raw));
  } catch {
    throw new FrameRefused("the header isn't UTF-8 JSON");
  }
  if (!isObject(header)) throw new FrameRefused("the header isn't a JSON object");
  return header;
}

function isObject(value: unknown): value is Header {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function field(header: Header, name: string): unknown {
  if (!(name in header)) throw new FrameRefused(`the header has no ${name}`);
  return header[name];
}

function int(header: Header, name: string, least: number, most: number): number {
  const value = field(header, name);
  if (typeof value !== "number" || !Number.isInteger(value) || value < least || value > most) {
    throw new FrameRefused(`${name} is a whole number from ${least} to ${most}`);
  }
  return value;
}

function number(header: Header, name: string, least: number, most: number): number {
  const value = field(header, name);
  if (typeof value !== "number" || !Number.isFinite(value) || value < least || value > most) {
    throw new FrameRefused(`${name} is a number from ${least} to ${most}`);
  }
  return value;
}

function bool(header: Header, name: string): boolean {
  const value = field(header, name);
  if (typeof value !== "boolean") throw new FrameRefused(`${name} is true or false`);
  return value;
}

function optionalBool(header: Header, name: string, fallback = true): boolean {
  if (!(name in header)) return fallback;
  return bool(header, name);
}

function string(header: Header, name: string, most = MAX_HEADER): string {
  const value = field(header, name);
  if (typeof value !== "string" || value.length > most) {
    throw new FrameRefused(`${name} is text of at most ${most} UTF-16 units`);
  }
  return value;
}

function oneOf<T extends string>(header: Header, name: string, choices: readonly T[]): T {
  const value = field(header, name);
  const choice = choices.find((each) => each === value);
  if (choice === undefined) throw new FrameRefused(`${name} is one of ${choices.join(", ")}`);
  return choice;
}

function noBody(body: Uint8Array): void {
  if (body.length > 0) throw new FrameRefused("only a frame carries a body");
}

const TO_VIEWER = new Map<number, Parse<ToViewer>>([
  [
    0x01,
    (header, body) => {
      if (body.length < 2 || body[0] !== 0xff || body[1] !== 0xd8 || body.length > MAX_JPEG) {
        throw new FrameRefused(`a frame carries a JPEG of at most ${MAX_JPEG} bytes`);
      }
      return { type: "frame", seq: int(header, "seq", 0, Number.MAX_SAFE_INTEGER), jpeg: body };
    },
  ],
  [
    0x02,
    (header, body) => {
      noBody(body);
      return {
        type: "status",
        chrome: oneOf(header, "chrome", ["live", "closed"] as const),
        window: bool(header, "window"),
      };
    },
  ],
  [
    0x03,
    (header, body) => {
      noBody(body);
      return { type: "copied", text: string(header, "text", MAX_TEXT) };
    },
  ],
  [
    0x04,
    (header, body) => {
      noBody(body);
      return {
        type: "page",
        url: string(header, "url"),
        title: string(header, "title"),
        back: optionalBool(header, "back", true),
        forward: optionalBool(header, "forward", true),
      };
    },
  ],
  [
    0x05,
    (header, body) => {
      noBody(body);
      return { type: "go_refused", url: string(header, "url", MAX_URL) };
    },
  ],
  [
    0x06,
    (header, body) => {
      noBody(body);
      const raw = field(header, "tabs");
      if (!Array.isArray(raw) || raw.length > MAX_TABS) {
        throw new FrameRefused(`tabs is a list of at most ${MAX_TABS} items`);
      }
      const tabs: TabItem[] = raw.map((each) => {
        if (!isObject(each)) throw new FrameRefused("each tab is a JSON object");
        return {
          id: string(each, "id", 256),
          url: string(each, "url", MAX_URL),
          title: string(each, "title", MAX_URL),
          active: bool(each, "active"),
        };
      });
      return { type: "tabs", tabs };
    },
  ],
  [
    0x07,
    (header, body) => {
      noBody(body);
      return {
        type: "dialog",
        kind: oneOf(header, "kind", ["alert", "confirm", "prompt", "beforeunload"] as const),
        message: string(header, "message", MAX_URL),
        defaultText: string(header, "defaultText", MAX_URL),
        open: bool(header, "open"),
      };
    },
  ],
  [
    0x08,
    (header, body) => {
      const pngMagic =
        body.length >= 8 &&
        body[0] === 0x89 &&
        body[1] === 0x50 &&
        body[2] === 0x4e &&
        body[3] === 0x47 &&
        body[4] === 0x0d &&
        body[5] === 0x0a &&
        body[6] === 0x1a &&
        body[7] === 0x0a;
      if (!pngMagic || body.length > MAX_PNG) {
        throw new FrameRefused(`a crisp frame carries a PNG of at most ${MAX_PNG} bytes`);
      }
      return {
        type: "crisp_frame",
        seq: int(header, "seq", 0, Number.MAX_SAFE_INTEGER),
        png: body,
      };
    },
  ],
  [
    0x09,
    (header, body) => {
      noBody(body);
      return { type: "cursor", cursor: oneOf(header, "cursor", CURSORS) };
    },
  ],
  [
    0x0a,
    (header, body) => {
      noBody(body);
      return {
        type: "file_chooser",
        multiple: bool(header, "multiple"),
        open: bool(header, "open"),
      };
    },
  ],
  [
    0x0b,
    (header, body) => {
      noBody(body);
      const raw = field(header, "downloads");
      if (!Array.isArray(raw) || raw.length > MAX_DOWNLOADS) {
        throw new FrameRefused(`downloads is a list of at most ${MAX_DOWNLOADS} items`);
      }
      const downloads: DownloadItem[] = raw.map((each) => {
        if (!isObject(each)) throw new FrameRefused("each download is a JSON object");
        return {
          id: string(each, "id", 128),
          name: string(each, "name", 255),
          state: oneOf(each, "state", ["progressing", "completed", "failed", "unknown"] as const),
          received: int(each, "received", 0, Number.MAX_SAFE_INTEGER),
          total: int(each, "total", 0, Number.MAX_SAFE_INTEGER),
        };
      });
      return { type: "downloads", downloads };
    },
  ],
  [
    0x0c,
    (header, body) => {
      if (body.length > MAX_FILE_BYTES) {
        throw new FrameRefused(`a download carries at most ${MAX_FILE_BYTES} bytes`);
      }
      return {
        type: "download_data",
        id: string(header, "id", 128),
        name: string(header, "name", 255),
        data: body,
      };
    },
  ],
  [
    0x0d,
    (header, body) => {
      noBody(body);
      return {
        type: "media",
        hasMedia: bool(header, "hasMedia"),
        playing: bool(header, "playing"),
        muted: bool(header, "muted"),
      };
    },
  ],
]);

const FROM_VIEWER: {
  [T in FromViewer["type"]]: [kind: number, parse: Parse<Extract<FromViewer, { type: T }>>];
} = {
  view: [
    0x41,
    (header, body) => {
      noBody(body);
      const scale = number(header, "scale", 0, MAX_SCALE);
      if (scale === 0) throw new FrameRefused("scale is above 0");
      return {
        type: "view",
        width: int(header, "width", 1, MAX_SIDE),
        height: int(header, "height", 1, MAX_SIDE),
        scale,
        keys: oneOf(header, "keys", ["mac", "pc"] as const),
      };
    },
  ],
  pointer: [
    0x42,
    (header, body) => {
      noBody(body);
      return {
        type: "pointer",
        seq: int(header, "seq", 0, Number.MAX_SAFE_INTEGER),
        x: number(header, "x", 0, 1),
        y: number(header, "y", 0, 1),
        action: oneOf(header, "action", ["down", "up", "move", "wheel"] as const),
        button: oneOf(header, "button", ["left", "middle", "right", "none"] as const),
        clicks: int(header, "clicks", 0, MAX_COUNT),
        modifiers: int(header, "modifiers", 0, MODIFIERS),
        dx: number(header, "dx", -Infinity, Infinity),
        dy: number(header, "dy", -Infinity, Infinity),
      };
    },
  ],
  key: [
    0x43,
    (header, body) => {
      noBody(body);
      return {
        type: "key",
        action: oneOf(header, "action", ["down", "up"] as const),
        key: string(header, "key"),
        code: string(header, "code"),
        keyCode: int(header, "keyCode", 0, MAX_COUNT),
        modifiers: int(header, "modifiers", 0, MODIFIERS),
        repeat: bool(header, "repeat"),
        location: int(header, "location", 0, 3),
      };
    },
  ],
  text: [
    0x44,
    (header, body) => {
      noBody(body);
      return { type: "text", text: string(header, "text", MAX_TEXT) };
    },
  ],
  copy: [
    0x45,
    (header, body) => {
      noBody(body);
      return { type: "copy", cut: bool(header, "cut") };
    },
  ],
  nav: [
    0x46,
    (header, body) => {
      noBody(body);
      return {
        type: "nav",
        action: oneOf(header, "action", ["back", "forward", "reload", "go"] as const),
        url: string(header, "url", MAX_URL),
      };
    },
  ],
  tab: [
    0x47,
    (header, body) => {
      noBody(body);
      return {
        type: "tab",
        action: oneOf(header, "action", ["switch", "new", "close"] as const),
        tabId: string(header, "tabId", 256),
        url: string(header, "url", MAX_URL),
      };
    },
  ],
  dialog_answer: [
    0x48,
    (header, body) => {
      noBody(body);
      return {
        type: "dialog_answer",
        accept: bool(header, "accept"),
        text: string(header, "text", MAX_URL),
      };
    },
  ],
  find: [
    0x49,
    (header, body) => {
      noBody(body);
      return {
        type: "find",
        query: string(header, "query", 1024),
        forward: bool(header, "forward"),
      };
    },
  ],
  zoom: [
    0x4a,
    (header, body) => {
      noBody(body);
      return {
        type: "zoom",
        level: number(header, "level", 0.5, 2),
      };
    },
  ],
  file_upload: [
    0x4b,
    (header, body) => {
      if (body.length > MAX_FILE_BYTES) {
        throw new FrameRefused(`an upload carries at most ${MAX_FILE_BYTES} bytes`);
      }
      const name = string(header, "name", 255);
      if (!name) throw new FrameRefused("upload name is not empty");
      return { type: "file_upload", name, data: body };
    },
  ],
  download_get: [
    0x4c,
    (header, body) => {
      noBody(body);
      const id = string(header, "id", 128);
      if (!id) throw new FrameRefused("download id is not empty");
      return { type: "download_get", id };
    },
  ],
  media_action: [
    0x4d,
    (header, body) => {
      noBody(body);
      return {
        type: "media_action",
        action: oneOf(header, "action", ["toggle_mute", "toggle_play"] as const),
      };
    },
  ],
};
