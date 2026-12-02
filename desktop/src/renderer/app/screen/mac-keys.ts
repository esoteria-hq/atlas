// Take over from a Mac: the user's ⌘ shortcuts reach the cloud computer's Linux Chrome as Ctrl,
// and ⌘V types the Mac's clipboard text into it key by key (its screen takes no clipboard from a
// viewer: infra/cloud-computer's Xvnc runs with -AcceptCutText=0), with the modifiers the user
// holds let go first and only up to `PASTE_LIMIT` characters. The pasted text is never logged.

export interface MacKeysOptions {
  /** noVNC's `RFB.sendKey`: no `down` sends a press and a release. */
  sendKey(keysym: number, code: string | null, down?: boolean): void;
  /** The Mac's clipboard text, through `window.atlas.clipboard`. */
  readClipboard(): Promise<string>;
  /** Whether the user holds control now; nothing is sent while Atlas does. */
  takingInput(): boolean;
  /** Each paste typed: `typed` of the clipboard's `whole` characters, fewer past `PASTE_LIMIT`. */
  onPasted?(typed: number, whole: number): void;
}

/** The most characters one ⌘V types. Each is a key press and release the cloud computer's Chrome
 * takes one at a time, so a whole document would keep the page typing for minutes with no way
 * to stop it; this many covers any password, code, address or short message in a few seconds. */
export const PASTE_LIMIT = 2_000;

const XK_CONTROL_L = 0xffe3;
const XK_RETURN = 0xff0d;
const XK_TAB = 0xff09;
/** The keys noVNC sends for each modifier a paste may be pressed with, both sides: on a Mac it
 * sends Option as Mode_switch (left) and ISO_Level3_Shift (right). Typing with one still down on
 * the cloud computer turns letters into capitals or other symbols. */
const MODIFIER_KEYS: readonly (readonly [
  held: "shiftKey" | "altKey" | "ctrlKey",
  keys: readonly (readonly [keysym: number, code: string])[],
])[] = [
  [
    "shiftKey",
    [
      [0xffe1, "ShiftLeft"],
      [0xffe2, "ShiftRight"],
    ],
  ],
  [
    "altKey",
    [
      [0xff7e, "AltLeft"],
      [0xfe03, "AltRight"],
    ],
  ],
  [
    "ctrlKey",
    [
      [0xffe3, "ControlLeft"],
      [0xffe4, "ControlRight"],
    ],
  ],
];
// Keys macOS keeps for itself, whatever has focus: quit, hide, minimise, switch app or window.
const MAC_OWN = new Set(["KeyQ", "KeyH", "KeyM", "Tab", "Backquote"]);

/** Listens on `target` ahead of noVNC's keyboard (capture phase, so noVNC never sees ⌘ or a ⌘
 * shortcut); returns the stop. */
export function macKeysToCloud(target: HTMLElement, options: MacKeysOptions): () => void {
  const onKey = (event: KeyboardEvent) => {
    if (!options.takingInput()) return;
    if (event.key === "Meta") {
      event.stopImmediatePropagation();
      return;
    }
    if (!event.metaKey || MAC_OWN.has(event.code)) return;
    const keysym = shortcutKeysym(event);
    if (keysym === null) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    // macOS sends no key-up for a key pressed with ⌘ held, so each shortcut is a whole press.
    if (event.type !== "keydown") return;
    if (event.code === "KeyV") {
      const held = MODIFIER_KEYS.filter(([flag]) => event[flag]).flatMap(([, keys]) => keys);
      void options
        .readClipboard()
        .then((text) => {
          if (!options.takingInput()) return;
          // Only let go: pressing them again could leave one stuck down once the user lets go.
          for (const [keysym, code] of held) options.sendKey(keysym, code, false);
          const { typed, whole } = typeText(text, options.sendKey);
          options.onPasted?.(typed, whole);
        })
        .catch(() => undefined);
      return;
    }
    options.sendKey(XK_CONTROL_L, "ControlLeft", true);
    options.sendKey(keysym, event.code, undefined);
    options.sendKey(XK_CONTROL_L, "ControlLeft", false);
  };
  target.addEventListener("keydown", onKey, true);
  target.addEventListener("keyup", onKey, true);
  return () => {
    target.removeEventListener("keydown", onKey, true);
    target.removeEventListener("keyup", onKey, true);
  };
}

/** The key's own character by its place on the keyboard (KeyC is c on any layout), else the
 * character it typed; null for a key with no character (arrows, Delete), left to noVNC. */
function shortcutKeysym(event: KeyboardEvent): number | null {
  const place = /^(?:Key([A-Z])|Digit([0-9]))$/.exec(event.code);
  const character = place ? (place[1] ?? place[2] ?? "").toLowerCase() : event.key;
  return [...character].length === 1 ? characterKeysym(character) : null;
}

/** Types `text` up to `PASTE_LIMIT` characters, composed first: a Mac often copies "é" as e and a
 * separate accent (a Finder name always does), which would arrive as two keys. */
function typeText(
  text: string,
  sendKey: MacKeysOptions["sendKey"],
): { typed: number; whole: number } {
  const characters = [...text.replace(/\r\n?/g, "\n").normalize("NFC")];
  const typed = characters.slice(0, PASTE_LIMIT);
  for (const character of typed) {
    if (character === "\n") sendKey(XK_RETURN, null, undefined);
    else if (character === "\t") sendKey(XK_TAB, null, undefined);
    else if (!/\p{Cc}/u.test(character)) sendKey(characterKeysym(character), null, undefined);
  }
  return { typed: typed.length, whole: characters.length };
}

/** X11's keysym for a character: Latin-1 as its code point, any other as 0x01000000 plus it. */
function characterKeysym(character: string): number {
  const point = character.codePointAt(0) ?? 0;
  return point < 0x100 ? point : 0x01000000 + point;
}
