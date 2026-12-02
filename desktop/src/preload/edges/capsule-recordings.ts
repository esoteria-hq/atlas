// window.atlas.capsuleRecordings: whether screen recordings show the capsule (Akash's D4). Main
// answers in main/capsule-recordings.ts (`answerCapsuleRecordings`).
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Show the capsule in recordings: off by default. Absent at the website, which has no
     * capsule. */
    capsuleRecordings?: {
      read(): Promise<boolean>;
      /** Switches it; resolves with whether it is on now. */
      set(on: boolean): Promise<boolean>;
    };
  }
}

export const capsuleRecordingsEdge = edge("capsuleRecordings", {
  read: invoke("atlas:capsule-recordings"),
  set: invoke("atlas:capsule-recordings-set", 1),
});
