// window.atlas.keys: the Dictate and Compose keys chosen on this computer, and whether they work
// now. Main answers in main/key-choices.ts (`answerKeyChoices`) and main/keys.ts
// (`answerKeyWatch`).
import type { KeyChoices } from "../../shared/keys";
import type { KeysHealth } from "../../shared/key-health";
import { custom, edge, event, invoke, send, sync } from "../edge";
import { keyChoicesOf, keptKeyChoices } from "../../shared/keys";

declare module "../bridge" {
  interface AtlasBridge {
    /** The keys chosen on this computer (`src/shared/keys.ts`). */
    keys: {
      /** As they are now. */
      now(): KeyChoices;
      /** Applies new keys: null once they are held and saved, else why nothing changed. */
      choose(choices: KeyChoices): Promise<string | null>;
      /** The user is pressing a new chord in Settings: the keys start nothing until false. */
      capture(on: boolean): void;
      /** Each new choice, from any window; returns the unsubscribe. */
      onChange(listener: (choices: KeyChoices) => void): () => void;
      /** Whether the keys work now, and why not (src/shared/key-health.ts has the words). */
      health(): Promise<KeysHealth>;
      /** Each change in it; returns the unsubscribe. */
      onHealth(listener: (health: KeysHealth) => void): () => void;
      /** Arms the keys again now (a helper that didn't start, a permission just turned on). */
      retry(): Promise<KeysHealth>;
      /** Sets the globe key's "Press 🌐 key to" to Do Nothing. */
      fixGlobeKey(): Promise<KeysHealth>;
    };
  }
}

type Kept = ReturnType<typeof keptKeyChoices>;
const now = sync<Kept>("atlas:keys-now");
const changed = event<(choices: unknown) => void>("atlas:keys-changed");
const choose = invoke<(kept: Kept) => Promise<string | null>>("atlas:keys-choose", 1);

export const keysEdge = edge(
  "keys",
  {
    now: custom((pipe) => {
      // Asked of main once, then kept up to date by its news, so a key's name is known as a page
      // draws.
      let keysNow: KeyChoices | null = null;
      pipe.on(changed, (choices) => {
        keysNow = keyChoicesOf(choices, pipe.platform);
      });
      return (): KeyChoices => {
        keysNow ??= keyChoicesOf(pipe.sendSync(now), pipe.platform);
        return keysNow;
      };
    }),
    choose: custom((pipe) => (choices: KeyChoices) => pipe.invoke(choose, keptKeyChoices(choices))),
    capture: send("atlas:keys-capture", 1),
    onChange: custom(
      (pipe) => (listener: (choices: KeyChoices) => void) =>
        pipe.on(changed, (choices) => listener(keyChoicesOf(choices, pipe.platform))),
    ),
    health: invoke("atlas:keys-health"),
    onHealth: event("atlas:keys-health-changed"),
    retry: invoke("atlas:keys-retry"),
    fixGlobeKey: invoke("atlas:keys-fix-globe"),
  },
  { now, changed, choose },
);
