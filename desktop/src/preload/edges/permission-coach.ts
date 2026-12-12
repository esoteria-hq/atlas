// window.atlas.permissionCoach: the floating macOS drag-to-allow permission coach window. Main
// answers in main/permission-coach/coach-window.ts.
import { edge, event, send } from "../edge";
import type { CoachAction, CoachView } from "../permission-coach";

declare module "../bridge" {
  interface AtlasBridge {
    permissionCoach?: {
      onView(listener: (view: CoachView) => void): () => void;
      ready(): void;
      act(action: CoachAction): void;
      startDrag(iconDataUrl?: string): void;
    };
  }
}

export const permissionCoachEdge = edge("permissionCoach", {
  onView: event("permission-coach:view"),
  ready: send("permission-coach:ready"),
  act: send("permission-coach:action", 1),
  startDrag: send("permission-coach:start-drag", 1),
});
