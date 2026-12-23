// The one microphone and capsule Dictate and Compose share: a Compose press takes them from a
// Dictate take, and a Dictate press closes what Compose shows, so Tab can't type it unseen.
import type { GestureAction, KeyGesture } from "./hotkeys";

interface Takes {
  handle(action: GestureAction): void;
}

export interface DictateOnMic extends Takes {
  readonly busy: boolean;
  readonly recovering?: boolean;
  /** Another press takes the capsule: what the user said and nothing took is kept for them. */
  keepWords?(): void;
  cancel(): void;
}

export interface ComposeOnMic extends Takes {
  readonly listeningNow: boolean;
  /** Listening, working, or showing an answer or questions. */
  readonly active: boolean;
  cancel(): void;
}

/** What the Dictate key's gesture does with each action. `gesture` is the Dictate key's own,
 * named lazily since it is built around this. */
export function dictateHears(
  dictate: Takes,
  gesture: () => Pick<KeyGesture, "reset">,
  compose: Pick<ComposeOnMic, "listeningNow" | "active" | "cancel">,
): (action: GestureAction) => void {
  return (action) => {
    if (compose.listeningNow) {
      gesture().reset();
      return;
    }
    if (action.kind === "prepare" && compose.active) compose.cancel();
    dictate.handle(action);
  };
}

export function composeHears(
  compose: Takes,
  dictate: Pick<DictateOnMic, "busy" | "cancel" | "recovering" | "keepWords">,
): (action: GestureAction) => void {
  return (action) => {
    if (action.kind === "prepare" && (dictate.busy || dictate.recovering)) {
      dictate.keepWords?.();
      dictate.cancel();
    }
    compose.handle(action);
  };
}
