// Saved terminal presets for Atlas Code's interactive PTY pane, kept in localStorage.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { isRecord, isString, isStringOrNull, readJson } from "../../shared/narrow";
import { keep, readKept } from "./kept";

const STORAGE_KEY = "atlas:code-terminal-presets:v1";

export interface CodeTerminalPreset {
  readonly id: string;
  readonly name: string;
  readonly command: string;
  readonly workspaceRoot: string | null;
  readonly previewUrl?: string;
  readonly builtIn?: boolean;
}

export const BUILT_IN_CODE_PRESETS: readonly CodeTerminalPreset[] = [
  {
    id: "builtin:claude",
    name: "Claude Code",
    command: "claude",
    workspaceRoot: null,
    builtIn: true,
  },
  {
    id: "builtin:codex",
    name: "Codex",
    command: "codex",
    workspaceRoot: null,
    builtIn: true,
  },
  {
    id: "builtin:agy",
    name: "Antigravity",
    command: "agy",
    workspaceRoot: null,
    builtIn: true,
  },
];

const BUILT_IN_IDS = new Set(BUILT_IN_CODE_PRESETS.map((preset) => preset.id));

function normalizeWorkspaceRoot(root: string | null | undefined): string | null {
  if (!root) return null;
  const trimmed = root.trim();
  if (!trimmed) return null;
  if (trimmed === "/" || /^[a-zA-Z]:[\\/]?$/.test(trimmed)) return trimmed;
  return trimmed.replace(/[\\/]+$/, "");
}

function normalizePreviewUrl(raw: string | undefined): string | undefined {
  if (!raw) return undefined;
  const trimmed = raw.trim();
  if (!trimmed) return undefined;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  if (/^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:\/|$)/i.test(trimmed)) {
    return `http://${trimmed}`;
  }
  return undefined;
}

function parseStoredPreset(entry: unknown): CodeTerminalPreset | null {
  if (!isRecord(entry)) return null;
  if (!isString(entry.id) || !isString(entry.name) || !isString(entry.command)) return null;
  if (!isStringOrNull(entry.workspaceRoot)) return null;
  const id = entry.id.trim();
  const name = entry.name.trim();
  const command = entry.command.trim();
  if (!id || !name || !command || BUILT_IN_IDS.has(id)) return null;
  const previewUrl = isString(entry.previewUrl) ? normalizePreviewUrl(entry.previewUrl) : undefined;
  return {
    id,
    name,
    command,
    workspaceRoot: normalizeWorkspaceRoot(entry.workspaceRoot),
    ...(previewUrl ? { previewUrl } : {}),
  };
}

function readStoredPresets(): readonly CodeTerminalPreset[] {
  const raw = readKept(STORAGE_KEY);
  if (!raw) return [];
  const parsed = readJson(raw);
  if (!Array.isArray(parsed)) return [];
  const seen = new Set<string>();
  const presets: CodeTerminalPreset[] = [];
  for (const entry of parsed) {
    const valid = parseStoredPreset(entry);
    if (!valid || seen.has(valid.id)) continue;
    seen.add(valid.id);
    presets.push(valid);
  }
  return presets;
}

function writeStoredPresets(presets: readonly CodeTerminalPreset[]): void {
  $customCodePresets.set(presets);
  keep(STORAGE_KEY, presets.length > 0 ? JSON.stringify(presets) : null);
}

let fallbackSeq = 0;

function createPresetId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `preset:${crypto.randomUUID()}`;
  }
  fallbackSeq += 1;
  return `preset:${Date.now()}-${fallbackSeq}`;
}

export const $customCodePresets = atom<readonly CodeTerminalPreset[]>(readStoredPresets());

function customPresetsForWorkspace(
  workspaceRoot: string | null,
  customPresets: readonly CodeTerminalPreset[],
): readonly CodeTerminalPreset[] {
  const normalized = normalizeWorkspaceRoot(workspaceRoot);
  return customPresets.filter(
    (preset) =>
      preset.workspaceRoot === null || (normalized !== null && preset.workspaceRoot === normalized),
  );
}

/** Lists matching saved presets for `workspaceRoot` (repo + global) followed by built-in ones. */
export function listPresetsForWorkspace(
  workspaceRoot: string | null,
  customPresets: readonly CodeTerminalPreset[] = $customCodePresets.get(),
): readonly CodeTerminalPreset[] {
  return [...customPresetsForWorkspace(workspaceRoot, customPresets), ...BUILT_IN_CODE_PRESETS];
}

/** Validates and saves a user terminal preset; returns null when name or command is blank. */
export function saveCodePreset(input: {
  readonly name: string;
  readonly command: string;
  readonly workspaceRoot: string | null;
  readonly previewUrl?: string;
}): CodeTerminalPreset | null {
  const name = input.name.trim();
  const command = input.command.trim();
  if (!name || !command) return null;
  const previewUrl = normalizePreviewUrl(input.previewUrl);
  const created: CodeTerminalPreset = {
    id: createPresetId(),
    name,
    command,
    workspaceRoot: normalizeWorkspaceRoot(input.workspaceRoot),
    ...(previewUrl ? { previewUrl } : {}),
  };
  writeStoredPresets([created, ...$customCodePresets.get()]);
  return created;
}

/** Deletes a saved user preset by id; built-in presets cannot be deleted. */
export function deleteCodePreset(id: string): boolean {
  if (BUILT_IN_IDS.has(id)) return false;
  const current = $customCodePresets.get();
  const next = current.filter((preset) => preset.id !== id);
  if (next.length === current.length) return false;
  writeStoredPresets(next);
  return true;
}

/** Removes all user-saved presets while keeping built-in presets available. */
export function resetCodePresets(): void {
  writeStoredPresets([]);
}

/** Re-reads stored presets from localStorage, falling back safely on corrupt JSON. */
export function hydrateCodePresets(): readonly CodeTerminalPreset[] {
  const loaded = readStoredPresets();
  $customCodePresets.set(loaded);
  return loaded;
}

/** Reactive preset groups for a given Atlas Code workspace root. */
export function useCodePresets(workspaceRoot: string | null): {
  readonly custom: readonly CodeTerminalPreset[];
  readonly builtIn: readonly CodeTerminalPreset[];
  readonly all: readonly CodeTerminalPreset[];
} {
  const stored = useStore($customCodePresets);
  const custom = customPresetsForWorkspace(workspaceRoot, stored);
  return {
    custom,
    builtIn: BUILT_IN_CODE_PRESETS,
    all: [...custom, ...BUILT_IN_CODE_PRESETS],
  };
}
