// Custom Atlas Code keyboard shortcuts persisted in localStorage with conflict checks and resets.
import { useStore } from "@nanostores/react";
import { isRecord, readJson } from "../../shared/narrow";
import {
  $codeShortcuts,
  CODE_SHORTCUT_ACTIONS,
  type CodeShortcutAction,
  type CodeShortcutHandlers,
  type CodeShortcutMap,
  comboFromKeyEvent,
  DEFAULT_CODE_SHORTCUTS,
  formatShortcutKeys,
  isMacPlatform,
  isReservedCombo,
  matchesShortcut,
  normalizeCombo,
} from "../lib/use-custom-shortcut";
import { holdKept, keep, readKept } from "./kept";
import { codeWorkspaceItem, type CodeWorkspaceTab, type SidePane } from "./side-pane";

export {
  $codeShortcuts,
  CODE_SHORTCUT_ACTIONS,
  comboFromKeyEvent,
  DEFAULT_CODE_SHORTCUTS,
  formatShortcutKeys,
  isMacPlatform,
  isReservedCombo,
  matchesShortcut,
  normalizeCombo,
  type CodeShortcutAction,
};

const STORAGE_KEY = "atlas:code-shortcuts:v1";

/** Keeps custom Code shortcuts across Sign out's storage reset. */
export const holdCodeShortcuts = () => holdKept([STORAGE_KEY]);

type SetCodeShortcutResult =
  | { ok: true; combo: string }
  | { ok: false; reason: "invalid" | "reserved" }
  | { ok: false; reason: "conflict"; conflictWith: CodeShortcutAction };

function readStoredMap(): CodeShortcutMap {
  const base: CodeShortcutMap = { ...DEFAULT_CODE_SHORTCUTS };
  const raw = readKept(STORAGE_KEY);
  if (!raw) return base;
  const parsed = readJson(raw);
  if (!isRecord(parsed)) return base;
  const overrides = new Map<CodeShortcutAction, string>();
  for (const { action } of CODE_SHORTCUT_ACTIONS) {
    const value = parsed[action];
    if (typeof value !== "string") continue;
    const normalized = normalizeCombo(value);
    if (normalized) overrides.set(action, normalized);
  }
  for (const [action, combo] of overrides) base[action] = combo;
  const seen = new Set<string>();
  for (const { action } of CODE_SHORTCUT_ACTIONS) {
    if (seen.has(base[action])) return { ...DEFAULT_CODE_SHORTCUTS };
    seen.add(base[action]);
  }
  return base;
}

function persist(shortcuts: CodeShortcutMap): void {
  if (!hasCustomCodeShortcuts(shortcuts)) {
    keep(STORAGE_KEY, null);
    return;
  }
  keep(STORAGE_KEY, JSON.stringify(shortcuts));
}

/** Hydrates `$codeShortcuts` from storage; called on module load and available for tests. */
export function reloadCodeShortcutsFromStorage(): CodeShortcutMap {
  const next = readStoredMap();
  $codeShortcuts.set(next);
  return next;
}

reloadCodeShortcutsFromStorage();

export function hasCustomCodeShortcuts(shortcuts: CodeShortcutMap): boolean {
  return CODE_SHORTCUT_ACTIONS.some(
    ({ action, defaultCombo }) => shortcuts[action] !== defaultCombo,
  );
}

export function codeShortcutLabel(action: CodeShortcutAction): string {
  return CODE_SHORTCUT_ACTIONS.find((entry) => entry.action === action)?.label ?? action;
}

/** Updates one Code shortcut after normalizing and checking for conflicts with other actions. */
export function setCodeShortcut(action: CodeShortcutAction, combo: string): SetCodeShortcutResult {
  if (isReservedCombo(combo)) return { ok: false, reason: "reserved" };
  const normalized = normalizeCombo(combo);
  if (!normalized) return { ok: false, reason: "invalid" };
  const current = $codeShortcuts.get();
  for (const entry of CODE_SHORTCUT_ACTIONS) {
    if (entry.action !== action && current[entry.action] === normalized) {
      return { ok: false, reason: "conflict", conflictWith: entry.action };
    }
  }
  const next: CodeShortcutMap = { ...current, [action]: normalized };
  $codeShortcuts.set(next);
  persist(next);
  return { ok: true, combo: normalized };
}

/** Resets one Code shortcut to its default unless another action currently holds that combo. */
export function resetCodeShortcut(action: CodeShortcutAction): SetCodeShortcutResult {
  return setCodeShortcut(action, DEFAULT_CODE_SHORTCUTS[action]);
}

/** Resets all Code shortcuts to their defaults and clears stored overrides. */
export function resetCodeShortcuts(): void {
  $codeShortcuts.set({ ...DEFAULT_CODE_SHORTCUTS });
  keep(STORAGE_KEY, null);
}

export function useCodeShortcutMap(): CodeShortcutMap {
  return useStore($codeShortcuts);
}

interface CodeWorkspaceShortcutTarget {
  sessionId: string | null;
  paneCodeTab: CodeWorkspaceTab | null;
  lastCodeTab: CodeWorkspaceTab | undefined;
  sidePane: SidePane;
  splitActive: boolean;
  closeSplit: () => void;
}

/** Builds the live SessionPage action handlers wired into `useCodeShortcuts`. */
export function buildCodeWorkspaceShortcuts({
  sessionId,
  paneCodeTab,
  lastCodeTab,
  sidePane,
  splitActive,
  closeSplit,
}: CodeWorkspaceShortcutTarget): CodeShortcutHandlers {
  const openTab = (tab: CodeWorkspaceTab): boolean => {
    if (!sessionId) return false;
    if (splitActive) closeSplit();
    sidePane.open(sessionId, codeWorkspaceItem(sessionId, tab));
    return true;
  };
  return {
    toggleWorkspace: () => {
      if (!sessionId) return false;
      if (paneCodeTab !== null) {
        sidePane.close(sessionId);
        return true;
      }
      return openTab(lastCodeTab ?? "changes");
    },
    focusChanges: () => openTab("changes"),
    focusPr: () => openTab("pr"),
    focusTerminal: () => openTab("terminal"),
    focusBrowser: () => openTab("browser"),
    closeSplit: () => {
      if (!splitActive) return false;
      closeSplit();
      return true;
    },
  };
}
