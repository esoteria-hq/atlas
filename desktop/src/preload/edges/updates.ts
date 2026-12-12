// window.atlas.updates: this app against the newest build, and saving drafts before an update or a
// quit. Main answers in main/update-runtime.ts and main/draft-runtime.ts.
import type { ReleaseChannel } from "../../shared/client-version";
import type { UpdateState } from "../bridge";
import { custom, edge, event, invoke, send } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    updates: {
      state(): Promise<UpdateState>;
      check(): Promise<void>;
      onPrepare(listener: (id: string) => void): () => void;
      prepared(id: string, error: string | null): void;
      /** Each new answer main has; returns the unsubscribe. */
      onState(listener: (state: UpdateState) => void): () => void;
      /** Installs the newer build and restarts Atlas: null once that is under way, else why not. */
      install(): Promise<string | null>;
      /** Stops active work and installs the newer build now: null once under way, else why not. */
      stopAndInstall?(): Promise<string | null>;
      /** Moves packaged macOS Atlas into /Applications: null once moving, else why not. */
      moveToApplications?(): Promise<string | null>;
      /** Switches release channel ("stable" or "nightly") and re-checks. */
      setChannel?(channel: ReleaseChannel): Promise<UpdateState>;
    };
  }
}

const prepare = event<(id: string) => void>("atlas:update-prepare");
/** The page heard main's ask to save its drafts and is saving. */
const preparing = send<(id: string) => void>("atlas:update-preparing", 1);
const prepared = send<(id: string, error: string | null) => void>("atlas:update-prepared", 2);

export const updatesEdge = edge(
  "updates",
  {
    state: invoke("atlas:update-state"),
    check: invoke("atlas:update-check"),
    onPrepare: custom((pipe) => {
      const savers = new Set<(id: string) => void>();
      pipe.on(prepare, (id) => {
        if (savers.size === 0) {
          pipe.send(prepared, id, null);
          return;
        }
        pipe.send(preparing, id);
        for (const saver of savers) saver(id);
      });
      return (listener: (id: string) => void) => {
        savers.add(listener);
        return () => {
          savers.delete(listener);
        };
      };
    }),
    prepared,
    onState: event("atlas:update-state"),
    install: invoke("atlas:update-install"),
    stopAndInstall: invoke("atlas:update-stop-and-install"),
    moveToApplications: invoke("atlas:update-move-to-applications"),
    setChannel: invoke("atlas:update-channel", 1),
  },
  { prepare, preparing },
);
