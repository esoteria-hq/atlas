// Where this computer's Atlas files live: $ATLAS_HOME when set (a test run's own profile), else
// ~/.atlas. The same rule as the engine's `atlas.paths.atlas_home`.
import { homedir } from "node:os";
import { join, resolve } from "node:path";

export function atlasHome(): string {
  const home = process.env["ATLAS_HOME"];
  // Absolute, since Electron's app.setPath refuses a relative path and the app wouldn't start.
  return home ? resolve(home) : join(homedir(), ".atlas");
}
