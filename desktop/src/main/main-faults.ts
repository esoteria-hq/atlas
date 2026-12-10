// Faults nothing in main caught go to the desktop's log, and Atlas keeps running: without a
// listener Electron shows an error dialog the user can do nothing with.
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

export function described(fault: unknown): string {
  if (fault instanceof Error) return fault.stack ?? `${fault.name}: ${fault.message}`;
  return inspect(fault);
}
