// The keys main keeps on this computer, as window.atlas.keys serves them: what the rep chose, what
// main refuses, whether Settings is pressing a new chord, and whether the keys work (their health,
// tried again or the globe key fixed from Settings).
import type { AtlasBridge } from "../../src/preload/bridge";
import { HEALTHY, type KeysHealth } from "../../src/shared/key-health";
import { DEFAULT_KEYS, type KeyChoices } from "../../src/shared/keys";

export class FakeKeys {
  choices: KeyChoices = DEFAULT_KEYS;
  /** Why main refuses the next choice; null takes it. */
  refusal: string | null = null;
  readonly chosen: KeyChoices[] = [];
  readonly captures: boolean[] = [];
  private listeners: ((choices: KeyChoices) => void)[] = [];
  health: KeysHealth = HEALTHY;
  /** What a retry finds; the same health when not set. */
  afterRetry: KeysHealth | null = null;
  retries = 0;
  globeFixes = 0;
  private healthListeners: ((health: KeysHealth) => void)[] = [];

  /** Main's news of a change in the keys' health. */
  tell(health: KeysHealth): void {
    this.health = health;
    for (const listener of this.healthListeners) listener(health);
  }

  get bridge(): AtlasBridge["keys"] {
    return {
      now: () => this.choices,
      choose: async (choices) => {
        if (this.refusal) return this.refusal;
        this.chosen.push(choices);
        this.choices = choices;
        for (const listener of this.listeners) listener(choices);
        return null;
      },
      capture: (on) => this.captures.push(on),
      onChange: (listener) => {
        this.listeners.push(listener);
        return () => {
          this.listeners = this.listeners.filter((each) => each !== listener);
        };
      },
      health: async () => this.health,
      onHealth: (listener) => {
        this.healthListeners.push(listener);
        return () => {
          this.healthListeners = this.healthListeners.filter((each) => each !== listener);
        };
      },
      retry: async () => {
        this.retries += 1;
        if (this.afterRetry) this.tell(this.afterRetry);
        return this.health;
      },
      fixGlobeKey: async () => {
        this.globeFixes += 1;
        this.tell({ ...this.health, globeKeyAlso: null });
        return this.health;
      },
    };
  }
}
