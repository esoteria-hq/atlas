// The page view's rules for what the user does: where a press lands on the picture, and what a key
// becomes.
//
// Adapted from playwriter's `toViewportCoords` and wheel deltas
// (website/src/components/cdp-screencast.tsx, https://github.com/remorses/playwriter, MIT License,
// Copyright (c) 2026 Tommy D. Rossi) and vscode-edge-devtools' key and mouse rules
// (src/screencast/input.ts, https://github.com/microsoft/vscode-edge-devtools, MIT License,
// Copyright (c) Microsoft Corporation). Both licences are in THIRD_PARTY_NOTICES.md.
import { ALT, CTRL, type FromViewer, META, SHIFT } from "./page-frames";

type Pointer = Extract<FromViewer, { type: "pointer" }>;
type Key = Extract<FromViewer, { type: "key" }>;

const BUTTONS: Pointer["button"][] = ["left", "middle", "right"];
const WHEEL_LINE = 16;
const NARROWEST = 768;

export function mouseNavAction(button: number): "back" | "forward" | null {
  if (button === 3) return "back";
  if (button === 4) return "forward";
  return null;
}

export const modifiersOf = (event: MouseEvent | KeyboardEvent): number =>
  (event.altKey ? ALT : 0) |
  (event.ctrlKey ? CTRL : 0) |
  (event.metaKey ? META : 0) |
  (event.shiftKey ? SHIFT : 0);

/** Where `clientX`, `clientY` fall on an `image` drawn letterboxed into `box`, 0 to 1 from its
 * top left; null on the bars around it, unless `clamp` (a release must reach the page wherever it
 * is). */
export function onPicture(
  box: Pick<DOMRect, "left" | "top" | "width" | "height">,
  image: { width: number; height: number },
  clientX: number,
  clientY: number,
  clamp = false,
): { x: number; y: number } | null {
  if (box.width <= 0 || box.height <= 0 || image.width <= 0 || image.height <= 0) return null;
  const fit = Math.min(box.width / image.width, box.height / image.height);
  const width = image.width * fit;
  const height = image.height * fit;
  const x = (clientX - box.left - (box.width - width) / 2) / width;
  const y = (clientY - box.top - (box.height - height) / 2) / height;
  if (clamp) return { x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)) };
  return x < 0 || y < 0 || x > 1 || y > 1 ? null : { x, y };
}

export function pointerOf(
  event: MouseEvent,
  action: "down" | "up" | "move",
): Omit<Pointer, "seq" | "x" | "y"> {
  const held =
    event.buttons & 1
      ? "left"
      : event.buttons & 4
        ? "middle"
        : event.buttons & 2
          ? "right"
          : "none";
  return {
    type: "pointer",
    action,
    button: action === "move" ? held : (BUTTONS[event.button] ?? "left"),
    clicks: action === "move" ? 0 : Math.max(1, event.detail),
    modifiers: modifiersOf(event),
    dx: 0,
    dy: 0,
  };
}

export function wheelOf(
  event: WheelEvent,
  pageHeight: number,
  paneWidth = NARROWEST,
): Omit<Pointer, "seq" | "x" | "y"> {
  const factor = event.deltaMode === 1 ? WHEEL_LINE : event.deltaMode === 2 ? pageHeight : 1;
  const scale = paneWidth > 0 && paneWidth < NARROWEST ? NARROWEST / paneWidth : 1;
  return {
    type: "pointer",
    action: "wheel",
    button: "none",
    clicks: 0,
    modifiers: modifiersOf(event),
    dx: event.deltaX * factor * scale,
    dy: event.deltaY * factor * scale,
  };
}

const CLIPBOARD_CODES = new Set(["KeyC", "KeyX", "KeyV"]);

const clipboardShortcut = (event: KeyboardEvent, platform: string) => {
  const command =
    platform === "darwin" ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
  if (!command || event.altKey) return false;
  return ["c", "x", "v"].includes(event.key.toLowerCase()) || CLIPBOARD_CODES.has(event.code);
};

/** What a key becomes: a key the page gets, or null when the hidden field takes it (an input
 * method's or a dead key's, whose letter comes out as text) or the clipboard's events do. A
 * printable key with no Control or Command goes as a key, so the page sees its keydown, keypress
 * and keyup; the service types its letter from `key`. */
export function keyOf(event: KeyboardEvent, action: "down" | "up", platform: string): Key | null {
  if (event.isComposing || event.keyCode === 229 || event.key === "Dead" || event.key === "Process")
    return null;
  if (clipboardShortcut(event, platform)) return null;
  return {
    type: "key",
    action,
    key: event.key,
    code: event.code,
    keyCode: event.keyCode,
    modifiers: modifiersOf(event),
    repeat: event.repeat,
    location: event.location,
  };
}
