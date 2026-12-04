// The chosen Compose and Dictate bindings and press modes, kept current in every hint.
import { useEffect, useState } from "react";
import { dictateKeysNow } from "../../shared/key-health";
import { chordCaps, keyHintOf, keyNameFor, type KeyChoices, pcKeyNames } from "../../shared/keys";
import { onTheWeb } from "./platform";
import { useKeysHealth } from "./use-keys-health";

export interface ComposeKey {
  /** One keycap a key: ["⌥", "Space"]. */
  caps: string[];
  /** "⌥Space". */
  name: string;
  /** "Hold" or "Tap", as a hint starts: "Hold ⌥ Space and say…". */
  how: "Hold" | "Tap";
}

export function composeKeyOf(choices: KeyChoices): ComposeKey {
  if (onTheWeb())
    return { caps: ["Ctrl", "Shift", "Space"], name: "Ctrl+Shift+Space", how: "Hold" };
  return {
    caps: pcKeyNames(window.atlas.platform)
      ? keyNameFor({ key: choices.compose, platform: window.atlas.platform }).split("+")
      : chordCaps(choices.compose),
    name: keyNameFor({ key: choices.compose, platform: window.atlas.platform }),
    how: keyHintOf(choices, "compose", window.atlas.platform).how,
  };
}

/** Dictate's key as a hint draws it ("Hold fn to dictate"); null on the web, which has none. */
export function dictateKeyOf(choices: KeyChoices): ComposeKey | null {
  if (onTheWeb()) return null;
  const key = choices.dictate;
  const name = keyNameFor({ key, platform: window.atlas.platform });
  return {
    caps:
      key === "fn" || pcKeyNames(window.atlas.platform)
        ? keyNameFor({ key, platform: window.atlas.platform }).split("+")
        : chordCaps(key),
    name,
    how: keyHintOf(choices, "dictate", window.atlas.platform).how,
  };
}

function useKeyChoices(): KeyChoices {
  const [choices, setChoices] = useState(() => window.atlas.keys.now());
  useEffect(() => window.atlas.keys.onChange(setChoices), []);
  return choices;
}

/** The user's Compose key now, and again whenever they choose another. While the keys are in
 * trouble, ⌥ Space still works as a tap (shared/key-health.ts says so in every case), so every
 * printed invitation says Tap, never Hold (R119, D10): one change, every screen true. Null while
 * another app holds it (`KeysHealth.taken`), so no invitation names a key that never reaches
 * Atlas, as Dictate's names none while every key of it is held. */
export function useComposeKey(): ComposeKey | null {
  const key = composeKeyOf(useKeyChoices());
  const health = useKeysHealth();
  if (onTheWeb()) return key;
  if (health.taken.includes("compose")) return null;
  return health.trouble ? { ...key, how: "Tap" } : key;
}

/** The user's Dictate key now, and again whenever they choose another or main holds a backup
 * (`dictateKeysNow`); null on the web, and on Linux until a key there can be heard. */
export function useDictateKey(): ComposeKey | null {
  const now = dictateKeysNow(useKeyChoices(), useKeysHealth(), window.atlas.platform);
  return now && dictateKeyOf(now);
}

/** "hold ⌥Space", "tap ⌃⌥K": the key in a sentence. */
export const composeKeyWords = (key: ComposeKey): string => `${key.how.toLowerCase()} ${key.name}`;
