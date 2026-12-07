// Each editor keeps the fields the user changed and their attachment choices, bound to the reviewed
// revision, so a newer version of the card takes those fields over its own and keeps the rest.
// An editor that carries on an earlier launch's draft takes it over, so that draft goes.
import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import { createContext, use, useRef, useState, type SetStateAction } from "react";
import { isRecord, readJson } from "../../shared/narrow";

const PREFIX = "atlas.card-draft.";
const editor = crypto.randomUUID();
const $failedSaves = atom<ReadonlySet<string>>(new Set());
const unsaved = new Map<string, Draft | null>();

type Fields = string | Record<string, string>;
interface Draft {
  editor: string;
  saved_at: number;
  revision: number;
  /** The fields the user changed, by name, or a word draft's words; null when none changed. */
  fields: Fields | null;
  files: number[];
}
export interface DraftSubmission {
  editor: string;
  snapshot: Draft | null;
}
export const CardDraftContext = createContext<{
  id: string;
  revision: number;
  draft?: { current: () => DraftSubmission; saved: (draft: DraftSubmission) => void };
  editor?: string;
  /** The positions of the files the user took off, on the card as it shows now. */
  files?: readonly number[];
} | null>(null);

function failed(id: string, problem: boolean) {
  if ($failedSaves.get().has(id) === problem) return;
  const next = new Set($failedSaves.get());
  if (problem) next.add(id);
  else next.delete(id);
  $failedSaves.set(next);
}
export const useDraftSaveProblem = (id: string) => useStore($failedSaves).has(id);

function isPositions(value: unknown): value is number[] {
  return (
    Array.isArray(value) &&
    value.every((file: unknown) => typeof file === "number" && Number.isInteger(file) && file >= 0)
  );
}
function isFields(value: unknown): value is Fields {
  return (
    typeof value === "string" ||
    (isRecord(value) && Object.values(value).every((field) => typeof field === "string"))
  );
}
function parse(value: unknown): Draft | null {
  if (
    !isRecord(value) ||
    typeof value.revision !== "number" ||
    !Number.isInteger(value.revision) ||
    value.revision < 1 ||
    (value.fields !== null && !isFields(value.fields)) ||
    !isPositions(value.files)
  )
    return null;
  return {
    editor: typeof value.editor === "string" ? value.editor : "legacy",
    saved_at:
      typeof value.saved_at === "number" && Number.isFinite(value.saved_at) ? value.saved_at : 0,
    revision: value.revision,
    fields: value.fields,
    files: value.files,
  };
}
function keyOf(id: string, owner: string): string {
  return owner === "legacy" ? `${PREFIX}${id}` : `${PREFIX}${id}.${owner}`;
}
function read(key: string): Draft | null {
  if (unsaved.has(key)) return unsaved.get(key) ?? null;
  try {
    return parse(readJson(localStorage.getItem(key) ?? ""));
  } catch {
    return null;
  }
}
function drafts(id: string): Draft[] {
  const base = `${PREFIX}${id}`;
  const keys = new Set(
    [...unsaved.keys()].filter((key) => key === base || key.startsWith(`${base}.`)),
  );
  try {
    for (let index = 0; index < localStorage.length; index++) {
      const key = localStorage.key(index);
      if (key && (key === base || key.startsWith(`${base}.`))) keys.add(key);
    }
  } catch {
    /* This window still retains unsaved drafts. */
  }
  return [...keys]
    .flatMap((key) => {
      const draft = read(key);
      return draft ? [draft] : [];
    })
    .sort((a, b) => b.saved_at - a.saved_at);
}
export function draftSubmission({
  id,
  owner = editor,
}: {
  id: string;
  owner?: string;
}): DraftSubmission {
  const kept = drafts(id);
  return {
    editor: owner,
    snapshot: kept.find((draft) => draft.editor === owner) ?? kept[0] ?? null,
  };
}
function save(id: string, draft: Draft): void {
  const key = keyOf(id, draft.editor);
  try {
    localStorage.setItem(key, JSON.stringify(draft));
    unsaved.delete(key);
    failed(id, false);
  } catch {
    unsaved.set(key, draft);
    failed(id, true);
  }
}
/** A decision removes only the exact editor snapshot submitted, never another editor's work. */
export function clearSubmittedDraft({ id, draft }: { id: string; draft?: DraftSubmission }): void {
  const snapshot = draft?.snapshot;
  if (snapshot) remove(id, snapshot);
}
/** Saves `snapshot` as `draft`'s editor's. When that editor carried on another's draft (an earlier
 * launch's: each launch edits as a new editor), the other's goes, unless it changed since. */
function saveTakingOver(id: string, draft: DraftSubmission, snapshot: Draft): void {
  save(id, snapshot);
  const before = draft.snapshot;
  if (before && before.editor !== draft.editor) remove(id, before);
}
function remove(id: string, snapshot: Draft): void {
  const key = keyOf(id, snapshot.editor);
  if (JSON.stringify(read(key)) !== JSON.stringify(snapshot)) return;
  try {
    localStorage.removeItem(key);
    unsaved.delete(key);
    failed(id, false);
  } catch {
    unsaved.set(key, null);
    failed(id, true);
  }
}
export function saveDraftFiles({
  id,
  revision,
  files,
  draft,
}: {
  id: string;
  revision: number;
  files: number[];
  draft: DraftSubmission;
}): DraftSubmission {
  const snapshot: Draft = {
    editor: draft.editor,
    saved_at: Date.now(),
    revision,
    fields: draft.snapshot?.fields ?? null,
    files,
  };
  saveTakingOver(id, draft, snapshot);
  return { editor: draft.editor, snapshot };
}
function changedFrom(initial: Fields, value: Fields): Fields | null {
  if (typeof initial === "string" || typeof value === "string")
    return value === initial ? null : value;
  const changed = Object.entries(value).filter(([name, words]) => words !== initial[name]);
  return changed.length ? Object.fromEntries(changed) : null;
}
function matches<T extends Fields>(value: unknown, template: T): value is T {
  if (typeof template === "string") return typeof value === "string";
  return (
    isRecord(value) &&
    Object.keys(value).length === Object.keys(template).length &&
    Object.keys(template).every((key) => typeof value[key] === "string")
  );
}
/** `initial` with the user's changed fields in place of its own. */
function withChanges<T extends Fields>(initial: T, changed: unknown): T {
  if (!isRecord(initial) || !isRecord(changed))
    return matches(changed, initial) ? changed : initial;
  const names = new Set(Object.keys(initial));
  const theirs = Object.entries(changed).filter(([name]) => names.has(name));
  const merged: unknown = { ...initial, ...Object.fromEntries(theirs) };
  return matches(merged, initial) ? merged : initial;
}
/** Saving grants no action permission. Each editor keeps the fields its user changed, its files and
 * its base revision; mounted on a newer version, those fields take the place of that version's. */
export function useDraftFields<T extends Fields>(
  initial: T,
): [T, (value: SetStateAction<T>) => void] {
  const owner = use(CardDraftContext);
  const [restored] = useState(
    () =>
      owner?.draft?.current() ??
      (owner ? draftSubmission({ id: owner.id, owner: owner.editor }) : null),
  );
  const fallback = useRef(restored);
  const [fields, setFields] = useState<T>(() => withChanges(initial, restored?.snapshot?.fields));
  const latest = useRef(fields);
  const write = (next: SetStateAction<T>) => {
    const value = typeof next === "function" ? next(latest.current) : next;
    latest.current = value;
    const before = owner?.draft?.current() ?? fallback.current;
    if (owner && before) {
      const snapshot: Draft = {
        editor: before.editor,
        saved_at: Date.now(),
        revision: owner.revision,
        fields: changedFrom(initial, value),
        files: [...(owner.files ?? before.snapshot?.files ?? [])],
      };
      saveTakingOver(owner.id, before, snapshot);
      const next = { editor: before.editor, snapshot };
      if (owner.draft) owner.draft.saved(next);
      else fallback.current = next;
    }
    setFields(value);
  };
  return [fields, write];
}
export function SavedUnsentDraft({ id }: { id: string }) {
  const kept = drafts(id);
  if (!kept.length) return null;
  return (
    <details className="text-meta text-ink-2">
      <summary className="cursor-pointer underline underline-offset-2">Your unsent edits</summary>
      {kept.map((draft) => {
        const words =
          typeof draft.fields === "string"
            ? draft.fields
            : draft.fields
              ? Object.entries(draft.fields)
                  .map(([label, value]) => `${label}: ${value}`)
                  .join("\n\n")
              : "";
        return (
          <p key={draft.editor} className="m-0 mt-2 whitespace-pre-wrap">
            {words || "Your attachment choices were saved."}
          </p>
        );
      })}
    </details>
  );
}
