// window.atlas.feedback: send feedback with optional desktop logs and device diagnostics.
// Main answers in main/feedback.ts.
import type { FeedbackSubmitParams, FeedbackSubmitResult } from "../bridge";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Send feedback to the engine with optional desktop logs and device diagnostics
     * (main/feedback.ts); absent at the website. */
    feedback?: {
      send(input: FeedbackSubmitParams): Promise<FeedbackSubmitResult>;
    };
  }
}

export const feedbackEdge = edge("feedback", {
  send: invoke("atlas:feedback-send", 1),
});
