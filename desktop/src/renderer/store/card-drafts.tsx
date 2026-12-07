// Each editor keeps the fields the user changed and the files they took off, bound to the reviewed
// revision; over a newer version of the card, those fields keep the user's words and the rest take its.
// An editor that carries on an earlier launch's draft takes it over, so that draft goes.
import { atom } from "nanostores";
import { useStore } from "@nanostores/react";
import {
  type ContextType,
  createContext,
  type SetStateAction,
  use,
  useEffect,
  useRef,
  useState,
} from "react";
import { isRecord, readJson } from "../../shared/narrow";

const PREFIX = "atlas.card-draft.";
const editor = crypto.randomUUID();
const $failedSaves = atom<ReadonlySet<string>>(new Set());
const unsaved = new Map<string, Draft | null>();

type Fields = string | Record<string, string>;
/** What one editor keeps of the user's unsent edits, on the card's `revision`. */
interface Draft {
  editor: string;
  saved_at: number;
  revision: number;
  /** The fields the user changed, by name, or a word draft's words; null when none changed. */
  changed: Fields | null;
  /** The files the user took off, each by its `fileKey` on the card. */
  off: string[];
  /** Read from an earlier build, which kept every field (in `changed`) and the positions of the
   * files taken off: good only on the revision it was made on. */
  earlier?: { files: number[] };
}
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
export const CardDraftContext = createContext<{
  id: string;
  revision: number;
  draft?: { current: () => DraftSubmission; saved: (draft: DraftSubmission) => void };
  editor?: string;
  /** The files the user took off, as `Draft.off`. */
  off?: readonly string[];
  /** An earlier build's draft this card can't use, to delete. */
  dropped?: Draft | null;
  onKeptOver?: (kept: KeptOver) => void;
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
function isKeys(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((file: unknown) => typeof file === "string");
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
    value.revision < 1
  )
    return null;
  const at = {
    editor: typeof value.editor === "string" ? value.editor : "legacy",
    saved_at:
      typeof value.saved_at === "number" && Number.isFinite(value.saved_at) ? value.saved_at : 0,
    revision: value.revision,
  };
  if ("changed" in value)
    return (value.changed === null || isFields(value.changed)) && isKeys(value.off)
      ? { ...at, changed: value.changed, off: value.off }
      : null;
  return (value.fields === null || isFields(value.fields)) && isPositions(value.files)
    ? { ...at, changed: value.fields, off: [], earlier: { files: value.files } }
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
/** The editor's draft for a card on `revision`: an earlier build's draft made on another revision
 * can't say which fields the user changed, so it comes back as `dropped`, to delete. */
export function restoreDraft({ id, revision }: { id: string; revision: number }): {
  draft: DraftSubmission;
  dropped: Draft | null;
} {
  const draft = draftSubmission({ id });
  const saved = draft.snapshot;
  if (!saved?.earlier || saved.revision === revision) return { draft, dropped: null };
  return { draft: { editor: draft.editor, snapshot: null }, dropped: saved };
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
  const snapshot: Draft = {
    editor: draft.editor,
    saved_at: Date.now(),
    revision,
    changed: draft.snapshot?.changed ?? null,
    off,
  };
  saveTakingOver(id, draft, snapshot);
  return { editor: draft.editor, snapshot };
}
/** The fields of `to` that differ from `from`; any of `together` changed carries all of them. */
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
type Owner = NonNullable<ContextType<typeof CardDraftContext>>;
function keepIn({
  owner,
  before,
  changed,
}: {
  owner: Owner;
  before: DraftSubmission;
  changed: Fields | null;
}): DraftSubmission {
  const snapshot: Draft = {
    editor: before.editor,
    saved_at: Date.now(),
    revision: owner.revision,
    changed,
    off: [...(owner.off ?? before.snapshot?.off ?? [])],
  };
  saveTakingOver(owner.id, before, snapshot);
  const next = { editor: before.editor, snapshot };
  owner.draft?.saved(next);
  return next;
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
  const [restored] = useState(
    () =>
      owner?.draft?.current() ??
      (owner ? draftSubmission({ id: owner.id, owner: owner.editor }) : null),
  );
  const fallback = useRef(restored);
  const ownerNow = useRef(owner);
  const [base, setBase] = useState({ fields: initial, names, revision: owner?.revision });
  const [fields, setFields] = useState<T>(() => withChanges(initial, restored?.snapshot?.changed));
  const [kept, setKept] = useState<{ over: KeptOver | null; changed: Fields | null } | null>(() => {
    const saved = restored?.snapshot;
    if (!owner || !saved) return null;
    if (saved.earlier) {
      const to = withChanges(initial, saved.changed);
      return { over: null, changed: changedFrom({ from: initial, to, together }) };
    }
    if (saved.revision >= owner.revision) return null;
    const over = keptOver({ before: initial, after: initial, changed: saved.changed, names });
    return { over, changed: saved.changed };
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
    setKept({ over: keptBefore ? null : over, changed });
  }
  const write = (next: SetStateAction<T>) => {
    const value = typeof next === "function" ? next(latest.current) : next;
    latest.current = value;
    const before = owner?.draft?.current() ?? fallback.current;
    if (owner && before)
      fallback.current = keepIn({
        owner,
        before,
        changed: changedFrom({ from: base.fields, to: value, together }),
      });
    setFields(value);
  };
  useEffect(() => {
    ownerNow.current = owner;
    latest.current = fields;
  });
  const ownerId = owner?.id;
  const dropped = owner?.dropped;
  useEffect(() => {
    if (ownerId && dropped) remove(ownerId, dropped);
  }, [ownerId, dropped]);
  useEffect(() => {
    const now = ownerNow.current;
    if (!kept || !now) return;
    const before = now.draft?.current() ?? fallback.current;
    if (before?.snapshot) fallback.current = keepIn({ owner: now, before, changed: kept.changed });
    if (kept.over) now.onKeptOver?.(kept.over);
  }, [kept]);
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
          typeof draft.changed === "string"
            ? draft.changed
            : draft.changed
              ? Object.entries(draft.changed)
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
