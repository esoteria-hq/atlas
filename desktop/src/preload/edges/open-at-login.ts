// window.atlas.openAtLogin: whether Atlas starts when the user signs in to this computer. Main
// answers in main/open-at-login.ts (`answerOpenAtLogin`).
import { edge, invoke } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Whether Atlas starts when the user signs in to this computer (main/open-at-login.ts). Absent
     * at the website. */
    openAtLogin?: {
      /** On or off; null where this Atlas can't (development, a test profile). */
      read(): Promise<boolean | null>;
      /** Turns it on or off: what it is now, or null where it can't. */
      set(on: boolean): Promise<boolean | null>;
    };
  }
}

export const openAtLoginEdge = edge("openAtLogin", {
  read: invoke("atlas:open-at-login"),
  set: invoke("atlas:open-at-login-set", 1),
});
