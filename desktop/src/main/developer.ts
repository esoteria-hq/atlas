// Developer mode (Akash, 2026-10-11): what only the team sees (a durable task's run costs). On for a
// development build, for an install whose user-data folder holds a file named "developer"
// (`scripts/desktop-developer-mode on` writes it), or with ATLAS_DEVELOPER=1; off for every rep's
// install, with nothing in the app that turns it on. ATLAS_DEVELOPER=0 turns it off even in a
// development build, so a test copy shows exactly what a rep sees (verify-atlas `up --as-rep`).
import { existsSync } from "node:fs";
import { join } from "node:path";
import { app } from "electron";
import { answer } from "./answer";
import { developerEdge } from "../preload/edges/app";

export function isDeveloper(): boolean {
  if (process.env.ATLAS_DEVELOPER === "0") return false;
  return (
    !app.isPackaged ||
    process.env.ATLAS_DEVELOPER === "1" ||
    existsSync(join(app.getPath("userData"), "developer"))
  );
}

/** Answers the preload's one synchronous ask, once per window load. */
export function serveDeveloper(): void {
  answer(developerEdge, {
    on: isDeveloper,
  });
}
