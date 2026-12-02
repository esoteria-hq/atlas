// window.atlas.capsule: what main shows in the capsule window and what the user does there (its
// views' shapes: preload/capsule.ts). Main answers in main/capsule-actions.ts (`bindCapsule`) and
// tells it from main/capsule.ts.
import type { CapsuleAction, CapsuleView, CueKind, MicCommand, MicEvent } from "../capsule";
import { edge, event, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    capsule: {
      onView(listener: (view: CapsuleView) => void): () => void;
      onMic(listener: (command: MicCommand) => void): () => void;
      sendMic(event: MicEvent): void;
      /** Each sound main asks the capsule to play; returns the unsubscribe. */
      onCue(listener: (kind: CueKind) => void): () => void;
      /** Whether the user's Sounds switch is on, at start and on each change (P14). */
      onSounds?(listener: (on: boolean) => void): () => void;
      /** What the user did in Compose's big capsule. */
      act(action: CapsuleAction): void;
    };
  }
}

export const capsuleEdge = edge("capsule", {
  onView: event("capsule:view"),
  onMic: event("capsule:mic-command"),
  sendMic: send("capsule:mic-event", 1),
  onCue: event("capsule:cue"),
  onSounds: event("capsule:sounds"),
  act: send("capsule:action", 1),
});
