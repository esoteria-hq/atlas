// window.atlas for the browser preview: the renderer tests' fake bridge (tests/renderer/
// fake-bridge.ts) as the scene sets it, with what a browser can do itself: links open in a tab, and
// recording a meeting starts and stops. A sign-in never lands.
import type { MeetingCaptureState } from "../src/contract/generated";
import type { AtlasBridge } from "../src/preload/bridge";
import {
  DEV_SERVER,
  FakeAccount,
  type FakeCompose,
  fakeBridge,
} from "../tests/renderer/fake-bridge";
import type { FakeComputer } from "../tests/renderer/fake-grants";
import { type Scene, stoppedAccountIn, updateIn, verdictIn } from "./scenes";

/** Recording a meeting as main would say it goes: starting, recording, then saving to idle. */
function recorder(): AtlasBridge["meetings"] {
  let state: MeetingCaptureState = { state: "idle" };
  const listeners = new Set<(state: MeetingCaptureState) => void>();
  const become = (next: MeetingCaptureState) => {
    state = next;
    for (const listener of listeners) listener(state);
  };
  return {
    state: async () => state,
    start: async (meetingId) => {
      become({ state: "starting", meeting_id: meetingId });
      setTimeout(
        () =>
          become({
            state: "recording",
            meeting_id: meetingId,
            title: "Meeting",
            started_at: new Date().toISOString(),
          }),
        600,
      );
    },
    stop: async () => {
      become({ ...state, state: "saving" });
      setTimeout(() => become({ state: "idle" }), 900);
    },
    onState: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

export function previewBridge(
  scene: Scene,
  computer: FakeComputer,
  compose: FakeCompose,
): AtlasBridge {
  const stopped = stoppedAccountIn(scene);
  return {
    ...fakeBridge({
      computer,
      server: DEV_SERVER,
      checked: () => verdictIn(scene),
      // Offline from the start, not 20 s after the page opens.
      ...(scene === "offline" && {
        reach: {
          now: async () => "offline" as const,
          onChange: () => () => undefined,
          report: () => undefined,
          cantStart: async () => null,
        },
      }),
      update: updateIn(scene),
      compose,
      // First run: the Atlas sign-in was Google's, as a stand-in account (example.com).
      ...(scene === "first-run" && {
        account: new FakeAccount({
          email: "jordan.avery@example.com",
          signed_in_with: "google",
          devices: [],
          shared_key: false,
          mac_app: null,
        }),
      }),
      ...(stopped && { account: stopped }),
      // No provider signs a preview in; the page says it waits for the sign-in.
      openSignIn: async (url) => console.info("[preview] a sign-in would open", url),
    }),
    meetings: recorder(),
    whereAtlasRuns: {
      place: async () => ({ on: "esoteria", address: "wss://atlas.example" }) as const,
      connect: async () => ({ ok: true }) as const,
      switchToThisComputer: async () => "none-here" as const,
    },
    links: {
      open: (url) => {
        window.open(url, "_blank", "noopener");
      },
      openDriveFile: (link) => {
        window.open(link, "_blank", "noopener");
      },
    },
  };
}
