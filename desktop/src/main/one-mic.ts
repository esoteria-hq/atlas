// The one microphone and capsule Dictate and Compose share: a Compose press takes them from a
// Dictate take; a Dictate press while Compose listens is not heard (its gesture forgets it, so
// the next press is a press of its own), and one while Compose works or shows something closes it,
// so nothing of Compose's is left where Tab could type it unseen.
import type { GestureAction, KeyGesture } from "./hotkeys";

interface Takes {
  handle(action: GestureAction): void;
}

export interface DictateOnMic extends Takes {
  readonly busy: boolean;
  readonly recovering?: boolean;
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

/** What the Compose key's gesture does with each action. */
export function composeHears(
  compose: Takes,
  dictate: Pick<DictateOnMic, "busy" | "cancel" | "recovering">,
): (action: GestureAction) => void {
  return (action) => {
    if (action.kind === "prepare" && (dictate.busy || dictate.recovering)) dictate.cancel();
    compose.handle(action);
  };
}
