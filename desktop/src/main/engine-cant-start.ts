// Why Atlas on this computer stopped as it started: the words its engine, or the Mac launch
// agent's shell, left in the profile (engine-cant-start.txt, atlas/vault_key_needed.py), for the
// window to show while Atlas can't be reached, as the engine isn't there to ask. Only an Atlas at
// this computer's own address counts; an engine that starts takes the words away.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { onThisComputer } from "../shared/where-atlas-runs";
import { atlasHome } from "./atlas-home";
import { readConnection } from "./connection";

/** The most of the words the window is given, so a file grown by mistake never fills it. */
const MOST = 2_000;

export function engineCantStart(): string | null {
  const server = readConnection();
  if (!server || !onThisComputer(server.serverUrl)) return null;
  try {
    const said = readFileSync(join(atlasHome(), "engine-cant-start.txt"), "utf8").trim();
    return said ? said.slice(0, MOST) : null;
  } catch {
    return null;
  }
}
