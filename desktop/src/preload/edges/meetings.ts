// window.atlas.meetings: recording a call, and where the recording stands. Main answers and
// tells it in main/meetings/index.ts.
import type { MeetingCaptureState } from "../../contract/generated";
import { edge, event, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    meetings: {
      state(): Promise<MeetingCaptureState>;
      start(meetingId: string | null): Promise<void>;
      stop(): Promise<void>;
      onState(listener: (state: MeetingCaptureState) => void): () => void;
    };
  }
}

export const meetingsEdge = edge("meetings", {
  state: invoke("meetings:state"),
  start: invoke("meetings:start", 1),
  stop: invoke("meetings:stop"),
  onState: event("meetings:state"),
});
