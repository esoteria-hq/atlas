// Take over from a Mac: ⌘ shortcuts reach the cloud computer as Ctrl, and ⌘V types the clipboard.

// The cloud computer's Xvnc takes no clipboard from a viewer (-AcceptCutText=0), so ⌘V types it.
export interface MacKeysOptions {
  /** noVNC's `RFB.sendKey`: no `down` sends a press and a release. */
  sendKey(keysym: number, code: string | null, down?: boolean): void;
  readClipboard(): Promise<string>;
  takingInput(): boolean;
  onPasted?(typed: number, whole: number): void;
}

// The cloud computer's Chrome takes each character as its own key press, so a long paste types for
// minutes.
export const PASTE_LIMIT = 2_000;

const XK_CONTROL_L = 0xffe3;
const XK_RETURN = 0xff0d;
const XK_TAB = 0xff09;
/** noVNC sends a Mac's Option as Mode_switch (left) and ISO_Level3_Shift (right). */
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

/** Listens ahead of noVNC's keyboard (capture phase), so noVNC never sees ⌘; returns the stop. */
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

function shortcutKeysym(event: KeyboardEvent): number | null {
  const place = /^(?:Key([A-Z])|Digit([0-9]))$/.exec(event.code);
  const character = place ? (place[1] ?? place[2] ?? "").toLowerCase() : event.key;
  return [...character].length === 1 ? characterKeysym(character) : null;
}

/** A Mac often copies "é" as e and a separate accent (a Finder name always does). */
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
