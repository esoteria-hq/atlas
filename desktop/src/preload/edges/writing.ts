// window.atlas.writing: this Mac's Dictate choices. Main answers in main/writing-preferences.ts.
import type { WritingDraft } from "../../shared/writing-preferences";
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    writing?: {
      read(): Promise<WritingDraft | null>;
      /** Null once saved. Otherwise, why the choice couldn't be kept. */
      save(draft: WritingDraft): Promise<string | null>;
      forget(): Promise<void>;
    };
  }
}

export const writingEdge = edge("writing", {
  read: invoke("atlas:writing-read"),
  save: invoke("atlas:writing-save", 1),
  forget: invoke("atlas:writing-forget"),
});
