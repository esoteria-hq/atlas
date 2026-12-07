// Loading a page again when Chromium's network service went while the page waited for its answer.
// Chromium starts the service again, but a load it cut off never finishes and never fails, so its
// window stays blank: on a new Windows PC the service died as the main window first loaded, and
// 60 seconds later Atlas said it couldn't start (startup-recovery.ts). Loading again opens it.
import type { Details } from "electron";

/** Chromium's network service, as `child-process-gone` names it. */
export const NETWORK_SERVICE = "network.mojom.NetworkService";

export type GoneProcess = Pick<Details, "type" | "reason" | "serviceName">;

/** The part of a page's WebContents this needs. */
export interface LoadingPage {
  isWaitingForResponse(): boolean;
  isDestroyed(): boolean;
  reload(): void;
}

export interface ProcessEvents {
  on(name: "child-process-gone", listener: (event: unknown, details: GoneProcess) => void): void;
}

/** From now on, each time the network service goes, loads again every page still waiting for
 * its answer. */
export function reloadOnNetworkRestart(
  app: ProcessEvents,
  pages: () => readonly LoadingPage[],
  log: (line: string) => void,
): void {
  app.on("child-process-gone", (_event, { type, reason, serviceName }) => {
    // A clean exit is Atlas quitting.
    if (type !== "Utility" || serviceName !== NETWORK_SERVICE || reason === "clean-exit") return;
    const waiting = pages().filter((page) => !page.isDestroyed() && page.isWaitingForResponse());
    if (!waiting.length) return;
    const pagesWere = waiting.length === 1 ? "1 page was" : `${waiting.length} pages were`;
    const them = waiting.length === 1 ? "it" : "them";
    log(
      `[main] the network service went (${reason}) while ${pagesWere} loading: loading ${them} again`,
    );
    // On the next turn: Electron is still telling everyone the process went.
    setTimeout(() => {
      for (const page of waiting) if (!page.isDestroyed()) page.reload();
    }, 0);
  });
}
