// Developer mode: what only the team sees (a durable task's run costs); off on every user's
// install.
// On in a development build, with a `developer` file in user data, or ATLAS_DEVELOPER=1; =0 turns
// it off.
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

export function serveDeveloper(): void {
  answer(developerEdge, {
    on: isDeveloper,
  });
}
