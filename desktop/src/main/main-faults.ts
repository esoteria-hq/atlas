// Faults nothing in main caught: a throw in a timer or socket callback, a promise nobody waits on.
// Each goes to the desktop's log with its stack (and so, as an error line, to Compose's error
// beats), and Atlas keeps running. Without a listener, Electron shows an error dialog the user can
// do nothing with, and the log never hears of it. Keeping on is no worse than Electron's own
// default, which also keeps running after its dialog; what failed is in the log to fix.
import { inspect } from "node:util";

interface FaultSource {
  on(
    event: "uncaughtException" | "unhandledRejection",
    listener: (fault: unknown) => void,
  ): unknown;
}

/** Listens on `source` (main's `process`) from now on; `report` writes a line to the log. */
export function keepMainAlive(source: FaultSource, report: (line: string) => void): void {
  const told = (what: string) => (fault: unknown) => {
    try {
      report(`[main] ${what}: ${described(fault)}`);
    } catch {
      // The log is where it would have been told.
    }
  };
  source.on("uncaughtException", told("uncaught exception"));
  source.on("unhandledRejection", told("unhandled rejection"));
}

function described(fault: unknown): string {
  if (fault instanceof Error) return fault.stack ?? `${fault.name}: ${fault.message}`;
  return inspect(fault);
}
