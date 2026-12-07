// The chosen Compose and Dictate bindings and press modes, kept current in every hint.
import { useEffect, useState } from "react";
import { dictateKeysNow } from "../../shared/key-health";
import { chordCaps, keyHintOf, keyNameFor, type KeyChoices, pcKeyNames } from "../../shared/keys";
import { onTheWeb } from "./platform";
import { useKeysHealth } from "./use-keys-health";

export interface ComposeKey {
  /** One keycap a key: ["⌥", "Space"]. */
  caps: string[];
  name: string;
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

/** Dictate's key as a hint draws it; null on the web, which has none. */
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

/** The user's Compose key, live. Tap while the keys are in trouble, as ⌥ Space then works only as a
 * tap; null while another app holds it. */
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

export const composeKeyWords = (key: ComposeKey): string => `${key.how.toLowerCase()} ${key.name}`;
