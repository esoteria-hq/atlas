// Developer mode: what only the team sees (a durable task's run costs, the developer tools); off on
// every user's install.
// On in a development build or with a `developer` file in an installed Atlas's user data.
// ATLAS_DEVELOPER=0 turns it off; no variable turns it on: not ATLAS_DEVELOPER=1, nor a file in the
// profile ATLAS_HOME names. That is defence in depth, not a wall against whatever starts Atlas:
// --user-data-dir moves the user data, and on Linux so do XDG_CONFIG_HOME and HOME, while
// LD_PRELOAD there runs any code in Atlas. A program running as the user can write the file in
// its usual place anyway, so no other place in the user's reach would hold it better.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { app } from "electron";
import { answer } from "./answer";
import { developerEdge } from "../preload/edges/app";

export function isDeveloper(): boolean {
  if (process.env.ATLAS_DEVELOPER === "0") return false;
  if (!app.isPackaged) return true;
  return !process.env["ATLAS_HOME"] && existsSync(join(app.getPath("userData"), "developer"));
}

/** Whether a window may open the developer tools: in development, a test copy showing what a user
 * sees included, or in developer mode. */
export function mayOpenDevTools(): boolean {
  return !app.isPackaged || isDeveloper();
}

export function serveDeveloper(): void {
  answer(developerEdge, {
    on: isDeveloper,
  });
}
