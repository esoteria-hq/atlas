// Each editor keeps the fields the user changed and the files they took off, bound to the
// reviewed revision; over a newer version, those fields keep the user's words, the rest take its.
// An editor that carries on an earlier launch's draft takes it over, so that draft goes.
import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import { createContext, type SetStateAction, use, useEffect, useRef, useState } from "react";
import { isRecord, readJson } from "../../shared/narrow";
import { forgetFamily } from "./kept";

const PREFIX = "atlas.card-draft.";
const editor = crypto.randomUUID();
const $failedSaves = atom<ReadonlySet<string>>(new Set());
const unsaved = new Map<string, Draft | null>();

type Fields = string | Record<string, string>;
interface Saved {
  editor: string;
  saved_at: number;
  revision: number;
}
/** What one editor keeps of the user's unsent edits, on the card's `revision`: `changed` holds the
 * fields the user changed (or a word draft's words), `from` what the card had in them, and `off`
 * the files they took off, each by `fileKeys`; null where none changed. An earlier build kept every
 * field and the positions of the files taken off, which say which fields the user changed only on
 * the revision it was made on. */
export type Draft =
  | (Saved & { kind: "changed"; changed: Fields | null; from: Fields | null; off: string[] })
  | (Saved & { kind: "earlier"; fields: Fields | null; files: number[] });
export interface DraftSubmission {
  editor: string;
  snapshot: Draft | null;
}
/** What an editor kept when a newer version of its card took the place of the one under it, by
 * field name: `names` holds the editor's own words for a name, where it has some. */
export interface KeptOver {
  yours: string[];
  both: string[];
  dropped: string[];
  names: Readonly<Record<string, string>>;
}
/** An editor's card: on screen with its draft, files and the line it tells what it kept, or (as in
 * another window) only its id, revision and the editor whose draft it carries on. */
export type DraftOwner =
  | {
      kind: "card";
      id: string;
      revision: number;
      draft: { current: () => DraftSubmission; saved: (draft: DraftSubmission) => void };
      off: readonly string[];
      onKeptOver: (kept: KeptOver) => void;
    }
  | { kind: "window"; id: string; revision: number; editor: string };
export const CardDraftContext = createContext<DraftOwner | null>(null);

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
function isKeys(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((file: unknown) => typeof file === "string");
}
function isFields(value: unknown): value is Fields {
  return (
    typeof value === "string" ||
    (isRecord(value) && Object.values(value).every((field) => typeof field === "string"))
  );
}
const isFieldsOrNone = (value: unknown): value is Fields | null =>
  value === null || isFields(value);
function parse(value: unknown): Draft | null {
  if (
    !isRecord(value) ||
    typeof value.revision !== "number" ||
    !Number.isInteger(value.revision) ||
    value.revision < 1
  )
    return null;
  const at = {
    editor: typeof value.editor === "string" ? value.editor : "legacy",
    saved_at:
      typeof value.saved_at === "number" && Number.isFinite(value.saved_at) ? value.saved_at : 0,
    revision: value.revision,
  };
  if ("changed" in value) {
    const from = value.from ?? null;
    return isFieldsOrNone(value.changed) && isFieldsOrNone(from) && isKeys(value.off)
      ? { ...at, kind: "changed", changed: value.changed, from, off: value.off }
      : null;
  }
  return isFieldsOrNone(value.fields) && isPositions(value.files)
    ? { ...at, kind: "earlier", fields: value.fields, files: value.files }
    : null;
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
/** An earlier build's draft made on another revision can't say which fields the user changed. */
const setAside = (draft: Draft, revision: number) =>
  draft.kind === "earlier" && draft.revision !== revision;
/** The draft an editor carries on for a card on `revision`: its own, else the latest. */
export function draftSubmission({
  id,
  revision,
  owner = editor,
}: {
  id: string;
  revision: number;
  owner?: string;
}): DraftSubmission {
  const kept = drafts(id).filter((draft) => !setAside(draft, revision));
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
/** Sign out forgets every card's unsent edits, saved or waiting to save (store/sign-out.ts). */
export function forgetCardDrafts(): void {
  unsaved.clear();
  $failedSaves.set(new Set());
  forgetFamily(PREFIX);
}
/** A decision removes the exact editor snapshot submitted, never another editor's work, and the
 * earlier build's drafts the card set aside. */
export function clearSubmittedDraft({ id, draft }: { id: string; draft?: DraftSubmission }): void {
  const snapshot = draft?.snapshot;
  if (snapshot) remove(id, snapshot);
  for (const earlier of drafts(id)) if (earlier.kind === "earlier") remove(id, earlier);
}
function remove(id: string, snapshot: Draft): void {
  const key = keyOf(id, snapshot.editor);
  if (read(key)?.saved_at !== snapshot.saved_at) return;
  try {
    localStorage.removeItem(key);
    unsaved.delete(key);
    failed(id, false);
  } catch {
    unsaved.set(key, null);
    failed(id, true);
  }
}
const changedOf = (draft: Draft | null): Fields | null =>
  draft === null ? null : draft.kind === "changed" ? draft.changed : draft.fields;
/** Saves the user's edits as `draft`'s editor's on `revision`. When that editor carried on
 * another's draft (an earlier launch's: each launch edits as a new editor), the other's goes,
 * unless it changed since. */
function saveDraft({
  id,
  draft,
  revision,
  changed,
  from,
  off,
}: {
  id: string;
  draft: DraftSubmission;
  revision: number;
  changed: Fields | null;
  from: Fields | null;
  off: string[];
}): DraftSubmission {
  const snapshot: Draft = {
    kind: "changed",
    editor: draft.editor,
    saved_at: Date.now(),
    revision,
    changed,
    from,
    off,
  };
  save(id, snapshot);
  const before = draft.snapshot;
  if (before && before.editor !== draft.editor) remove(id, before);
  return { editor: draft.editor, snapshot };
}
export function saveDraftFiles({
  id,
  revision,
  off,
  draft,
}: {
  id: string;
  revision: number;
  off: string[];
  draft: DraftSubmission;
}): DraftSubmission {
  const before = draft.snapshot;
  return saveDraft({
    id,
    draft,
    revision,
    changed: changedOf(before),
    from: before?.kind === "changed" ? before.from : null,
    off,
  });
}
function changedFrom({
  from,
  to,
  together,
}: {
  from: Fields;
  to: Fields;
  together: readonly string[];
}): Fields | null {
  if (typeof from === "string" || typeof to === "string") return to === from ? null : to;
  const differs = Object.keys(to).filter((name) => to[name] !== from[name]);
  const names = differs.some((name) => together.includes(name))
    ? [...new Set([...differs, ...together.filter((name) => name in to)])]
    : differs;
  return names.length ? Object.fromEntries(names.map((name) => [name, to[name] ?? ""])) : null;
}
function matches<T extends Fields>(value: unknown, template: T): value is T {
  if (typeof template === "string") return typeof value === "string";
  return (
    isRecord(value) &&
    Object.keys(value).length === Object.keys(template).length &&
    Object.keys(template).every((key) => typeof value[key] === "string")
  );
}
function withChanges<T extends Fields>(initial: T, changed: unknown): T {
  if (!isRecord(initial) || !isRecord(changed))
    return matches(changed, initial) ? changed : initial;
  const names = new Set(Object.keys(initial));
  const theirs = Object.entries(changed).filter(([name]) => names.has(name));
  const merged: unknown = { ...initial, ...Object.fromEntries(theirs) };
  return matches(merged, initial) ? merged : initial;
}
const WORDS = "text";
function namesOf(changed: Fields | null): string[] {
  if (changed === null) return [];
  return typeof changed === "string" ? [WORDS] : Object.keys(changed);
}
function valueOf(fields: Fields, name: string): string | undefined {
  return typeof fields === "string" ? fields : fields[name];
}
/** What `base` held in the fields `changed` names. */
function fromOf(base: Fields, changed: Fields | null): Fields | null {
  if (changed === null) return null;
  if (typeof base === "string" || typeof changed === "string") return base;
  return Object.fromEntries(Object.keys(changed).map((name) => [name, base[name] ?? ""]));
}
function keptOver({
  before,
  after,
  changed,
  names,
}: {
  before: Fields;
  after: Fields;
  changed: Fields | null;
  names: Readonly<Record<string, string>>;
}): KeptOver {
  const yours = namesOf(changed);
  const kept = yours.filter((name) => valueOf(after, name) !== undefined);
  return {
    yours: kept,
    both: kept.filter((name) => valueOf(before, name) !== valueOf(after, name)),
    dropped: yours.filter((name) => valueOf(after, name) === undefined),
    names,
  };
}
function keepIn({
  owner,
  before,
  base,
  changed,
}: {
  owner: DraftOwner;
  before: DraftSubmission;
  base: Fields;
  changed: Fields | null;
}): DraftSubmission {
  const kept = before.snapshot;
  const next = saveDraft({
    id: owner.id,
    draft: before,
    revision: owner.revision,
    changed,
    from: fromOf(base, changed),
    off: [...(owner.kind === "card" ? owner.off : kept?.kind === "changed" ? kept.off : [])],
  });
  if (owner.kind === "card") owner.draft.saved(next);
  return next;
}
function restore(owner: DraftOwner | null): DraftSubmission | null {
  if (!owner) return null;
  if (owner.kind === "card") return owner.draft.current();
  return draftSubmission({ id: owner.id, revision: owner.revision, owner: owner.editor });
}
const NO_NAMES: Readonly<Record<string, string>> = {};
/** Saving grants no action permission. Each editor keeps the fields its user changed (a field in
 * `together` changed carries the others with it), its files and its revision. When a newer version
 * of the card takes the place of the one under it, the editor stays open: the user's changed fields
 * keep their words, every other field takes the newer version's, the draft is saved on that version
 * and `onKeptOver` hears what was kept. `names` gives fields the editor's own words. */
export function useDraftFields<T extends Fields>(
  initial: T,
  {
    together = [],
    names = NO_NAMES,
  }: { together?: readonly string[]; names?: Readonly<Record<string, string>> } = {},
): [T, (value: SetStateAction<T>) => void] {
  const owner = use(CardDraftContext);
  const [restored] = useState(() => restore(owner));
  const fallback = useRef(restored);
  const ownerNow = useRef(owner);
  const [base, setBase] = useState({ fields: initial, names, revision: owner?.revision });
  const [fields, setFields] = useState<T>(() =>
    withChanges(initial, changedOf(restored?.snapshot ?? null)),
  );
  const [kept, setKept] = useState<{
    over: KeptOver | null;
    base: Fields;
    changed: Fields | null;
  } | null>(() => {
    const saved = restored?.snapshot;
    if (!owner || !saved) return null;
    if (saved.kind === "earlier") {
      const to = withChanges(initial, saved.fields);
      return { over: null, base: initial, changed: changedFrom({ from: initial, to, together }) };
    }
    if (saved.revision >= owner.revision) return null;
    const over = keptOver({
      before: withChanges(initial, saved.from),
      after: initial,
      changed: saved.changed,
      names,
    });
    return { over, base: initial, changed: saved.changed };
  });
  const latest = useRef(fields);
  if (
    base.revision !== owner?.revision ||
    JSON.stringify(base.fields) !== JSON.stringify(initial)
  ) {
    const changed = changedFrom({ from: base.fields, to: fields, together });
    setBase({ fields: initial, names, revision: owner?.revision });
    setFields(withChanges(initial, changed));
    const keptBefore = (restored?.snapshot?.revision ?? 0) >= (owner?.revision ?? 1);
    const over = keptOver({
      before: base.fields,
      after: initial,
      changed,
      names: { ...base.names, ...names },
    });
    setKept({ over: keptBefore ? null : over, base: initial, changed });
  }
  const write = (next: SetStateAction<T>) => {
    const value = typeof next === "function" ? next(latest.current) : next;
    latest.current = value;
    const before = owner?.kind === "card" ? owner.draft.current() : fallback.current;
    if (owner && before) {
      const changed = changedFrom({ from: base.fields, to: value, together });
      fallback.current = keepIn({ owner, before, base: base.fields, changed });
    }
    setFields(value);
  };
  useEffect(() => {
    ownerNow.current = owner;
    latest.current = fields;
  });
  useEffect(() => {
    const now = ownerNow.current;
    if (!kept || !now) return;
    const before = now.kind === "card" ? now.draft.current() : fallback.current;
    if (before?.snapshot)
      fallback.current = keepIn({ owner: now, before, base: kept.base, changed: kept.changed });
    if (kept.over && now.kind === "card") now.onKeptOver(kept.over);
  }, [kept]);
  return [fields, write];
}
function wordsOf(changed: Fields | null): string {
  if (typeof changed === "string") return changed;
  if (!changed) return "";
  return Object.entries(changed)
    .filter(([, value]) => value.trim())
    .map(([label, value]) => `${label}: ${value}`)
    .join("\n\n");
}
/** After a card is decided: the unsent edits left in it, so a refusal keeps what the user typed. */
export function SavedUnsentDraft({ id }: { id: string }) {
  const kept = drafts(id).filter((draft) => draft.kind === "changed");
  if (!kept.length) return null;
  return (
    <details className="text-meta text-ink-2">
      <summary className="cursor-pointer underline underline-offset-2">Your unsent edits</summary>
      {kept.map((draft) => (
        <p key={draft.editor} className="m-0 mt-2 whitespace-pre-wrap">
          {wordsOf(changedOf(draft)) || "Your attachment choices were saved."}
        </p>
      ))}
    </details>
  );
}
/** While a card waits: the words an earlier build kept for it on an older version, which nobody can
 * tell apart from that version's own, so they weren't applied; the user can still copy them. They
 * go when the card is decided. */
export function EarlierUnsentDraft({ id, revision }: { id: string; revision: number }) {
  const earlier = drafts(id).filter((draft) => setAside(draft, revision));
  const words = earlier.map((draft) => wordsOf(changedOf(draft))).filter(Boolean);
  if (!words.length) return null;
  return (
    <details className="text-meta text-ink-2">
      <summary className="cursor-pointer underline underline-offset-2">Your unsent edits</summary>
      <p className="m-0 mt-2">From before Atlas updated this draft; they weren't applied.</p>
      {words.map((text, index) => (
        <p key={index} className="m-0 mt-2 whitespace-pre-wrap select-text">
          {text}
        </p>
      ))}
    </details>
  );
}
