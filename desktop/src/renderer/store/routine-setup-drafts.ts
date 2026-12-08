// Unfinished routine setup per Profile, kept until the routine is saved; the one owner of its keys.
import { useEffect, useState } from "react";
import { isRecord, isString, isStringOrNull, readJson } from "../../shared/narrow";
import type { Routine } from "../api/routines";
import { sentenceOf } from "../app/routines/routine-words";
import { forgetFamily } from "./kept";

type SetupDraft = {
  text: string;
  name: string | null;
};

const PREFIX = "routine-setup:";

/** Where the setup of `routineId` (null: a new routine, or the seed of `slot`) is kept for
 * `profile`. */
const setupDraftKey = (profile: string, routineId: string | null, slot?: string) =>
  `${PREFIX}${profile}:${routineId ?? slot ?? "new"}`;

/** Sign out forgets every routine's unfinished setup, for every Profile. */
export function forgetSetupDrafts() {
  forgetFamily(PREFIX);
}

/** Words a new routine's setup opens with, in place of the user's own new routine: a template's,
 * or a suggestion's to change first, each kept in its own `slot` ("template:week-ahead") once the
 * user changes them, so it never takes the place of the new routine they left unfinished. A
 * sentence they said with no slot is their own new routine's. */
export interface SetupSeed {
  sentence: string;
  name?: string | null;
  slot?: string;
}

/** The setup of `edit` (undefined: a new routine) for `profile`, kept as it is typed; a `seed`
 * opens on its words, or on the user's changes to them. */
export function useSetupDraft(edit: Routine | undefined, profile: string, seed?: SetupSeed) {
  const key = setupDraftKey(profile, edit?.id ?? null, seed?.slot);
  const [draft] = useState(() => {
    const kept = !seed || seed.slot ? readDraft(key) : null;
    return kept ?? (seed ? { text: seed.sentence, name: seed.name ?? null } : null);
  });
  const [text, setText] = useState(draft?.text ?? (edit ? sentenceOf(edit) : ""));
  const [name, setName] = useState<string | null>(draft?.name ?? edit?.name ?? null);
  const unchanged = !!seed?.slot && text === seed.sentence && name === (seed.name ?? null);
  useEffect(() => {
    try {
      if (unchanged) localStorage.removeItem(key);
      else localStorage.setItem(key, JSON.stringify({ text, name }));
    } catch {
      /* Storage can be disabled; the words are then kept only while the sheet is open. */
    }
  }, [key, text, name, unchanged]);
  return { text, setText, name, setName };
}

/** Let go of the setup of `routineId` (null: a new routine, or the seed of `slot`) for `profile`,
 * once it is saved. */
export function clearSetupDraft(profile: string, routineId: string | null, slot?: string) {
  try {
    localStorage.removeItem(setupDraftKey(profile, routineId, slot));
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
