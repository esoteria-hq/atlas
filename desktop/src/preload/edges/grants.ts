// window.atlas.grants: the permissions Atlas asks this computer for. Main answers in
// main/onboarding.ts (`startOnboarding`); reopen is signIn's channel (edges/sign-in.ts).
import type { GrantKey, GrantState, GrantStates } from "../bridge";
import { custom, edge, event, invoke } from "../edge";
import { reopen } from "./sign-in";

declare module "../bridge" {
  interface AtlasBridge {
    grants: {
      /** Each permission in `keys`, every one when none are named; one not named isn't read and
       * says unknown. Calls in the browser read other apps' Automation, which takes seconds on a
       * Mac, so a row that needn't wait reads without it. */
      read(keys?: readonly GrantKey[]): Promise<GrantStates>;
      /** Shows the permission's own prompt; resolves with what it is now. */
      ask(key: GrantKey): Promise<GrantState>;
      /** Opens the System Settings page it is turned on in. */
      openSettings(key: GrantKey): Promise<void>;
      /** Guides the user through one or more System Settings list permissions with the floating
       * drag-to-allow coach on macOS. */
      guide?(keys: readonly GrantKey[]): Promise<void>;
      /** Quits and opens Atlas again, so a switch macOS takes in only on a restart (Full Disk
       * Access) takes hold; a ready update installs on the way. */
      reopen(): Promise<void>;
      /** Those macOS took away since they were allowed and are still off. */
      lost(): Promise<GrantKey[]>;
      /** Not now: lets the lost ones still off go, so Atlas doesn't bring them up again. */
      letLostGo(): Promise<void>;
      /** Main found permissions macOS took away while Atlas runs; returns the unsubscribe. */
      onLost(listener: () => void): () => void;
    };
  }
}

export const grantsEdge = edge("grants", {
  read: invoke("atlas:grants", 1),
  ask: invoke("atlas:grant-ask", 1),
  openSettings: invoke("atlas:grant-settings", 1),
  guide: invoke("atlas:grant-guide", 1),
  reopen: custom((pipe) => () => pipe.invoke(reopen)),
  lost: invoke("atlas:grants-lost"),
  letLostGo: invoke("atlas:grants-lost-let-go"),
  onLost: event("atlas:grants-lost"),
});
