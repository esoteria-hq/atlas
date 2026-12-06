// The quit transaction saves drafts and starts a pending update only on an ordinary, safe quit.
import type { UpdateState } from "../preload/bridge";
import { SaveNotAnswered } from "./drafts";

interface QuitPorts {
  state(): Pick<UpdateState, "phase">;
  /** The staged build can be handed to the installer now, waiting on no check (`updater.ts`). */
  installable(): boolean;
  busy(): boolean;
  /** The ready update is of a version that couldn't start on this computer: a quit doesn't
   * install it on its own (updater.ts `heldBack`). */
  heldBack(): boolean;
  install(relaunch: boolean): Promise<string | null>;
  save(): Promise<void>;
  quit(): void;
  show(): void;
  fail(error: unknown): void;
  resetQuitting(): void;
}

type Quitting = "open" | "under way" | "let through";

/** Shutdown never starts an install; an ordinary quit a working window couldn't save for leaves the
 * window usable, and one the window doesn't answer goes on. A Quit
 * installs the staged build only when it can go now, and otherwise saves drafts and quits: it never
 * waits on a check under way. */
export function coordinateQuit(ports: QuitPorts) {
  let quitting: Quitting = "open";
  const move = (to: Quitting) => {
    if (quitting !== "let through") quitting = to;
  };
  return {
    shutdown: () => move("let through"),
    beforeQuit: async (event: { preventDefault(): void }) => {
      if (quitting === "let through" || ports.state().phase === "installing") return;
      event.preventDefault();
      ports.resetQuitting();
      if (quitting === "under way" || ports.state().phase === "verifying") return;
      move("under way");
      try {
        if (ports.installable() && !ports.heldBack() && !ports.busy()) {
          const refused = await ports.install(false);
          move("open");
          if (refused !== null) ports.show();
          return;
        }
        await ports.save().catch((error: unknown) => {
          if (!(error instanceof SaveNotAnswered)) throw error;
          console.warn(`[quit] the main window didn't answer the ask to save its drafts`);
        });
        move("let through");
        ports.quit();
      } catch (error) {
        ports.fail(error);
        move("open");
        ports.show();
      }
    },
  };
}
