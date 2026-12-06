// Retain unfinished routine setup per Profile: the words and the name, until the routine is saved.
// The one owner of its keys (stored-values.json): callers name the Profile and the routine, never
// a key, so clearing one can't reach what another owner keeps.
import { useEffect, useState } from "react";
import { isRecord, isString, isStringOrNull, readJson } from "../../shared/narrow";
import type { Routine } from "../api/routines";
import { sentenceOf } from "../app/routines/routine-words";

type SetupDraft = {
  text: string;
  name: string | null;
};

/** Where the setup of `routineId` (null: a new routine) is kept for `profile`. */
const setupDraftKey = (profile: string, routineId: string | null) =>
  `routine-setup:${profile}:${routineId ?? "new"}`;

/** Words a new routine's setup opens with, in place of any kept: a template's, or a suggestion's
 * to change first. */
export interface SetupSeed {
  sentence: string;
  name?: string | null;
}

/** The setup of `edit` (undefined: a new routine) for `profile`, kept as it is typed; a `seed`
 * replaces what was kept. */
export function useSetupDraft(edit: Routine | undefined, profile: string, seed?: SetupSeed) {
  const key = setupDraftKey(profile, edit?.id ?? null);
  const [draft] = useState(() =>
    seed ? { text: seed.sentence, name: seed.name ?? null } : readDraft(key),
  );
  const [text, setText] = useState(draft?.text ?? (edit ? sentenceOf(edit) : ""));
  const [name, setName] = useState<string | null>(draft?.name ?? edit?.name ?? null);
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify({ text, name }));
    } catch {
      /* Storage can be disabled; the words are then kept only while the sheet is open. */
    }
  }, [key, text, name]);
  return { text, setText, name, setName };
}

/** Let go of the setup of `routineId` (null: a new routine) for `profile`, once it is saved. */
export function clearSetupDraft(profile: string, routineId: string | null) {
  try {
    localStorage.removeItem(setupDraftKey(profile, routineId));
  } catch {
    /* Disabled storage holds no recoverable draft. */
  }
}

function readDraft(key: string): SetupDraft | null {
  let raw: string | null;
  try {
    raw = localStorage.getItem(key);
  } catch {
    return null;
  }
  const saved = raw ? readJson(raw) : null;
  if (!isRecord(saved) || !isString(saved.text) || !isStringOrNull(saved.name)) return null;
  return { text: saved.text, name: saved.name };
}
