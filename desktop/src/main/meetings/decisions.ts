// A reminder's Yes, Not now, timeout or dismissal persists until that meeting ends.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { isRecord, readJson } from "../../shared/narrow";
import { atlasHome } from "../atlas-home";

export class MeetingDecisions {
  private decisions: Record<string, number> = {};
  constructor(private readonly path = join(atlasHome(), "meeting-decisions.json")) {
    let saved: unknown;
    try {
      saved = readJson(readFileSync(path, "utf8"));
    } catch {
      /* No decisions on a first launch. */
    }
    if (!isRecord(saved)) return;
    for (const [key, expiry] of Object.entries(saved))
      if (typeof expiry === "number") this.decisions[key] = expiry;
  }
  has(key: string): boolean {
    return (this.decisions[key] ?? 0) > Date.now();
  }
  keep(key: string, until: number): void {
    this.decisions = Object.fromEntries(
      Object.entries(this.decisions).filter(([, expiry]) => expiry > Date.now()),
    );
    this.decisions[key] = until;
    mkdirSync(dirname(this.path), { recursive: true, mode: 0o700 });
    writeFileSync(`${this.path}.partial`, JSON.stringify(this.decisions), { mode: 0o600 });
    renameSync(`${this.path}.partial`, this.path);
  }
}
