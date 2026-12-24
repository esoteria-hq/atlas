// Pure custom shortcut parsing, matching, formatting, capture, and live window dispatch for Code.
import { useStore } from "@nanostores/react";
import { atom, map } from "nanostores";
import { useEffect, useRef } from "react";

export type CodeShortcutAction =
  "toggleWorkspace" | "focusChanges" | "focusPr" | "focusTerminal" | "focusBrowser" | "closeSplit";

export type CodeShortcutMap = Record<CodeShortcutAction, string>;

interface CodeShortcutMeta {
  readonly action: CodeShortcutAction;
  readonly label: string;
  readonly defaultCombo: string;
}

export const CODE_SHORTCUT_ACTIONS: readonly CodeShortcutMeta[] = [
  {
    action: "toggleWorkspace",
    label: "Toggle workspace panel",
    defaultCombo: "Mod+J",
  },
  {
    action: "focusChanges",
    label: "Open Changes tab",
    defaultCombo: "Mod+Shift+G",
  },
  { action: "focusPr", label: "Open PR tab", defaultCombo: "Mod+Shift+P" },
  {
    action: "focusTerminal",
    label: "Open Terminal tab",
    defaultCombo: "Mod+Shift+T",
  },
  {
    action: "focusBrowser",
    label: "Open Browser tab",
    defaultCombo: "Mod+Shift+B",
  },
  {
    action: "closeSplit",
    label: "Close split pane",
    defaultCombo: "Mod+Shift+W",
  },
];

export const DEFAULT_CODE_SHORTCUTS: Readonly<CodeShortcutMap> = {
  toggleWorkspace: "Mod+J",
  focusChanges: "Mod+Shift+G",
  focusPr: "Mod+Shift+P",
  focusTerminal: "Mod+Shift+T",
  focusBrowser: "Mod+Shift+B",
  closeSplit: "Mod+Shift+W",
};

/** Live custom Code shortcut bindings, hydrated and persisted by store/code-shortcuts.ts. */
export const $codeShortcuts = map<CodeShortcutMap>({
  ...DEFAULT_CODE_SHORTCUTS,
});

/** True while the user is recording a shortcut in ShortcutsModal, pausing live dispatch. */
export const $recordingShortcut = atom<boolean>(false);

const RESERVED_COMBOS = new Set(["Mod+Q", "Mod+C", "Mod+V", "Mod+X", "Mod+A", "Mod+Z", "Mod+/"]);

const MODIFIER_KEYS = new Set([
  "control",
  "ctrl",
  "shift",
  "alt",
  "altgraph",
  "meta",
  "os",
  "super",
  "dead",
  "unidentified",
  "process",
]);

const MODIFIER_ALIASES: Readonly<Record<string, "Mod" | "Ctrl" | "Alt" | "Shift">> = {
  mod: "Mod",
  cmd: "Mod",
  command: "Mod",
  meta: "Mod",
  "⌘": "Mod",
  ctrl: "Ctrl",
  control: "Ctrl",
  "⌃": "Ctrl",
  alt: "Alt",
  opt: "Alt",
  option: "Alt",
  "⌥": "Alt",
  shift: "Shift",
  "⇧": "Shift",
};

const NAMED_KEYS: Readonly<Record<string, string>> = {
  enter: "Enter",
  return: "Enter",
  tab: "Tab",
  space: "Space",
  " ": "Space",
  backspace: "Backspace",
  delete: "Delete",
  arrowup: "ArrowUp",
  up: "ArrowUp",
  arrowdown: "ArrowDown",
  down: "ArrowDown",
  arrowleft: "ArrowLeft",
  left: "ArrowLeft",
  arrowright: "ArrowRight",
  right: "ArrowRight",
  home: "Home",
  end: "End",
  pageup: "PageUp",
  pagedown: "PageDown",
};

const CODE_PUNCTUATION: Readonly<Record<string, string>> = {
  Slash: "/",
  Backslash: "\\",
  BracketLeft: "[",
  BracketRight: "]",
  Comma: ",",
  Period: ".",
  Minus: "-",
  Equal: "=",
  Semicolon: ";",
  Quote: "'",
  Backquote: "`",
};

const ASCII_KEY_RE = /^[a-z0-9/\\[\],.;'`=-]$/i;
const FUNCTION_KEY_RE = /^f([1-9]|1[0-2])$/i;

export function isMacPlatform(): boolean {
  return typeof window !== "undefined" && window.atlas?.platform === "darwin";
}

interface ParsedCombo {
  mod: boolean;
  ctrl: boolean;
  alt: boolean;
  shift: boolean;
  key: string;
}

function normalizeKeyToken(raw: string): string | null {
  const trimmed = raw === " " ? " " : raw.trim();
  if (!trimmed) return null;
  const lower = trimmed.toLowerCase();
  if (lower === "escape" || lower === "esc" || MODIFIER_KEYS.has(lower)) return null;
  if (lower in NAMED_KEYS) return NAMED_KEYS[lower] ?? null;
  if (FUNCTION_KEY_RE.test(trimmed)) return trimmed.toUpperCase();
  if (ASCII_KEY_RE.test(trimmed)) return trimmed.toUpperCase();
  return null;
}

function keyFromCode(code: string | undefined): string | null {
  if (!code) return null;
  if (code.startsWith("Key") && code.length === 4) return code.slice(3).toUpperCase();
  if (code.startsWith("Digit") && code.length === 6) return code.slice(5);
  return CODE_PUNCTUATION[code] ?? null;
}

function keyFromEvent(event: Pick<KeyboardEvent, "key" | "code">): string | null {
  const lower = event.key.toLowerCase();
  if (MODIFIER_KEYS.has(lower)) return null;
  if (/^[a-z]$/i.test(event.key)) return event.key.toUpperCase();
  const physical = keyFromCode(event.code);
  if (physical) return physical;
  return normalizeKeyToken(event.key);
}

function formatNormalized(parsed: ParsedCombo): string {
  const parts: string[] = [];
  if (parsed.mod) parts.push("Mod");
  if (parsed.ctrl) parts.push("Ctrl");
  if (parsed.alt) parts.push("Alt");
  if (parsed.shift) parts.push("Shift");
  parts.push(parsed.key);
  return parts.join("+");
}

function parseComboParts(combo: string): ParsedCombo | null {
  const rawParts = combo
    .split("+")
    .map((part) => part.trim())
    .filter(Boolean);
  if (rawParts.length < 2) return null;
  const state: ParsedCombo = {
    mod: false,
    ctrl: false,
    alt: false,
    shift: false,
    key: "",
  };
  for (const part of rawParts) {
    const mod = MODIFIER_ALIASES[part.toLowerCase()];
    if (mod === "Mod") state.mod = true;
    else if (mod === "Ctrl") state.ctrl = true;
    else if (mod === "Alt") state.alt = true;
    else if (mod === "Shift") state.shift = true;
    else {
      if (state.key) return null;
      const key = normalizeKeyToken(part);
      if (!key) return null;
      state.key = key;
    }
  }
  if (!state.key || (!state.mod && !state.ctrl && !state.alt)) return null;
  return state;
}

/** True when `combo` normalizes to a reserved OS, clipboard, or shortcuts-sheet combination. */
export function isReservedCombo(combo: string): boolean {
  const parsed = parseComboParts(combo);
  return parsed !== null && RESERVED_COMBOS.has(formatNormalized(parsed));
}

/** Canonicalizes a shortcut string (e.g. `"shift+cmd+g"` -> `"Mod+Shift+G"`), or null if invalid
 * or reserved. */
export function normalizeCombo(combo: string): string | null {
  const parsed = parseComboParts(combo);
  if (!parsed) return null;
  const canonical = formatNormalized(parsed);
  return RESERVED_COMBOS.has(canonical) ? null : canonical;
}

export type ShortcutCaptureOutcome =
  { kind: "combo"; combo: string } | { kind: "reserved" } | { kind: "missing_modifier" };

function parseEventCombo(
  event: Pick<KeyboardEvent, "key" | "code" | "metaKey" | "ctrlKey" | "altKey" | "shiftKey">,
  isMac: boolean,
): ParsedCombo | "missing_modifier" | null {
  const key = keyFromEvent(event);
  if (!key) return null;
  const mod = isMac ? event.metaKey : event.ctrlKey;
  const ctrl = isMac ? event.ctrlKey : false;
  const alt = event.altKey;
  const shift = event.shiftKey;
  if (!mod && !ctrl && !alt) return "missing_modifier";
  return { mod, ctrl, alt, shift, key };
}

/** Classifies a keydown event during shortcut recording, or returns null for bare modifiers. */
function classifyShortcutEvent(
  event: Pick<KeyboardEvent, "key" | "code" | "metaKey" | "ctrlKey" | "altKey" | "shiftKey">,
  isMac: boolean = isMacPlatform(),
): ShortcutCaptureOutcome | null {
  const parsed = parseEventCombo(event, isMac);
  if (parsed === null) return null;
  if (parsed === "missing_modifier") return { kind: "missing_modifier" };
  const combo = formatNormalized(parsed);
  return RESERVED_COMBOS.has(combo) ? { kind: "reserved" } : { kind: "combo", combo };
}

/** Builds a canonical shortcut string from a KeyboardEvent, or null if bare, invalid, or
 * reserved. */
export function comboFromKeyEvent(
  event: Pick<KeyboardEvent, "key" | "code" | "metaKey" | "ctrlKey" | "altKey" | "shiftKey">,
  isMac: boolean = isMacPlatform(),
): string | null {
  const outcome = classifyShortcutEvent(event, isMac);
  return outcome?.kind === "combo" ? outcome.combo : null;
}

/** True when `event` matches `combo` on the given platform. */
export function matchesShortcut(
  event: Pick<KeyboardEvent, "key" | "code" | "metaKey" | "ctrlKey" | "altKey" | "shiftKey">,
  combo: string,
  isMac: boolean = isMacPlatform(),
): boolean {
  const parsed = parseComboParts(combo);
  if (!parsed) return false;
  const key = keyFromEvent(event);
  if (key !== parsed.key) return false;
  if (isMac) {
    return (
      event.metaKey === parsed.mod &&
      event.ctrlKey === parsed.ctrl &&
      event.altKey === parsed.alt &&
      event.shiftKey === parsed.shift
    );
  }
  const wantCtrl = parsed.mod || parsed.ctrl;
  return (
    event.ctrlKey === wantCtrl &&
    !event.metaKey &&
    event.altKey === parsed.alt &&
    event.shiftKey === parsed.shift
  );
}

const DISPLAY_KEY: Readonly<Record<string, string>> = {
  Enter: "↵",
  ArrowUp: "↑",
  ArrowDown: "↓",
  ArrowLeft: "←",
  ArrowRight: "→",
  Backspace: "⌫",
  Delete: "Del",
};

/** Splits a shortcut string into ordered Keycap tokens for the current platform. */
export function formatShortcutKeys(combo: string, isMac: boolean = isMacPlatform()): string[] {
  const parsed = parseComboParts(combo);
  if (!parsed) return combo ? [combo] : [];
  const keys: string[] = [];
  if (isMac) {
    if (parsed.mod) keys.push("⌘");
    if (parsed.ctrl) keys.push("⌃");
    if (parsed.alt) keys.push("⌥");
    if (parsed.shift) keys.push("⇧");
  } else {
    if (parsed.mod || parsed.ctrl) keys.push("Ctrl");
    if (parsed.alt) keys.push("Alt");
    if (parsed.shift) keys.push("Shift");
  }
  keys.push(DISPLAY_KEY[parsed.key] ?? parsed.key);
  return keys;
}

export type CodeShortcutHandlers = Partial<Record<CodeShortcutAction, () => boolean>>;

/** Dispatches active custom Code shortcuts on window keydown while `enabled` and not recording. */
export function useCodeShortcuts(handlers: CodeShortcutHandlers, enabled: boolean): void {
  useStore($codeShortcuts);
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });
  useEffect(() => {
    if (!enabled) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if ($recordingShortcut.get() || event.isComposing || event.defaultPrevented) return;
      const current = latest.current;
      const bindings = $codeShortcuts.get();
      const mac = isMacPlatform();
      for (const { action } of CODE_SHORTCUT_ACTIONS) {
        const handler = current[action];
        if (!handler || !matchesShortcut(event, bindings[action], mac)) continue;
        if (handler()) {
          event.preventDefault();
          event.stopImmediatePropagation();
        }
        return;
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [enabled]);
}

/** Captures the next non-modifier keydown while recording a custom shortcut in ShortcutsModal. */
export function useShortcutCapture(
  active: boolean,
  onOutcome: (outcome: ShortcutCaptureOutcome) => void,
  onCancel: () => void,
): void {
  const latest = useRef({ onOutcome, onCancel });
  useEffect(() => {
    latest.current = { onOutcome, onCancel };
  });
  useEffect(() => {
    if (!active) return;
    $recordingShortcut.set(true);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || MODIFIER_KEYS.has(event.key.toLowerCase())) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.key === "Escape") {
        latest.current.onCancel();
        return;
      }
      const outcome = classifyShortcutEvent(event, isMacPlatform());
      if (outcome) latest.current.onOutcome(outcome);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => {
      $recordingShortcut.set(false);
      window.removeEventListener("keydown", onKeyDown, true);
    };
  }, [active]);
}
