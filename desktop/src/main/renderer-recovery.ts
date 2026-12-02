// Bringing a window's page back after its renderer process dies (a crash, running out of memory,
// killed), so the main window never stays blank and the capsule, which owns the microphone, never
// silently stops Dictate and Compose. A page that keeps dying stops being reloaded, and the user is
// asked to reload it or quit.
import { app, dialog, type RenderProcessGoneDetails } from "electron";

/** A page may die this many times within CRASH_WINDOW_MS and be reloaded each time; one more and
 * the user is asked instead, so a page that dies as it loads never reloads in a loop. */
export const CRASHES_BEFORE_ASKING = 3;
export const CRASH_WINDOW_MS = 60_000;

export type GoneDetails = Pick<RenderProcessGoneDetails, "reason" | "exitCode">;

/** The part of a window's WebContents this needs. */
export interface CrashablePage {
  on(name: "render-process-gone", listener: (event: unknown, details: GoneDetails) => void): void;
  reload(): void;
  isDestroyed(): boolean;
}

export interface RecoveryPorts {
  /** The window as the log names it. */
  name: string;
  /** What the user is asked when it keeps dying. */
  asking: string;
  log(line: string): void;
  /** Asks the user to reload the page or quit Atlas. */
  ask(words: string): Promise<"reload" | "quit">;
  quit(): void;
  /** Told each time the page died, before it is reloaded or the user asked. */
  gone?(): void;
  /** While true, a death is only logged: something else stands in for the window (Atlas couldn't
   * start, startup-recovery.ts), so it is neither reloaded nor asked about. */
  held?(): boolean;
}

/** Watches `page` for its process dying, from now until it is destroyed. */
export function recoverRenderer(page: CrashablePage, ports: RecoveryPorts): void {
  let deaths: number[] = [];
  let asking = false;
  const reload = () => {
    if (!page.isDestroyed()) page.reload();
  };
  page.on("render-process-gone", (_event, { reason, exitCode }) => {
    if (reason === "clean-exit") return;
    ports.log(`[window] ${ports.name}'s page died (${reason}, exit code ${exitCode})`);
    ports.gone?.();
    if (ports.held?.()) return;
    const now = Date.now();
    deaths = [...deaths.filter((at) => now - at < CRASH_WINDOW_MS), now];
    if (deaths.length <= CRASHES_BEFORE_ASKING) {
      // On the next turn: Electron is still telling everyone the process went.
      setTimeout(reload, 0);
      return;
    }
    if (asking) return;
    asking = true;
    ports.log(`[window] ${ports.name} keeps dying: asking the user to reload it or quit`);
    void ports
      .ask(ports.asking)
      .catch(() => "reload" as const)
      .then((answer) => {
        asking = false;
        if (answer === "quit") {
          ports.quit();
          return;
        }
        deaths = [];
        reload();
      });
  });
}

/** The ports on this computer: the desktop's log, a native dialog and Atlas's own quit. */
export function recoveryOnThisComputer(name: string, asking: string): RecoveryPorts {
  return {
    name,
    asking,
    log: (line) => console.warn(line),
    ask: async (words) => {
      const { response } = await dialog.showMessageBox({
        type: "warning",
        message: words,
        detail: "Reload it, or quit Atlas and open it again.",
        buttons: ["Reload", "Quit Atlas"],
        defaultId: 0,
        cancelId: 0,
      });
      return response === 1 ? "quit" : "reload";
    },
    quit: () => app.quit(),
  };
}
