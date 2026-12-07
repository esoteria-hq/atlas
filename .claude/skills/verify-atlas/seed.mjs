// `seed`: the sample world. seed-contacts.csv's people and companies as Rolodex pages, the file
// kept as a drop on Connectors keeps it and logged read (seed-rolodex.py), seed-world.py's cards.
import { spawnSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { profileVaultKey } from "./fixture-modes.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO = join(HERE, "../../..");

/** Seeds the run's profile, then reloads the main window so it reads what was seeded. */
export async function seed(state, rpc, withMain, fail) {
  // seed-rolodex.py writes the pages a reading of seed-contacts.csv would, keeps the file as a
  // drop on Connectors keeps it, and logs it read, so no reading (which needs the model) waits.
  // Under the productivity fixture, whose scripted Link holds it, the Link purchase waits in Link
  // as a real one does (seed-world.py --link).
  const link = state.fixture === "productivity" ? ["--link"] : [];
  for (const [script, ...flags] of [["seed-rolodex.py"], ["seed-world.py", ...link]]) {
    const ran = spawnSync("uv", ["run", "python", join(HERE, script), ...flags], {
      cwd: REPO,
      env: { ...process.env, ATLAS_HOME: state.home, ATLAS_VAULT_KEY: profileVaultKey(state.home) },
      encoding: "utf8",
    });
    if (ran.status !== 0) fail(`${script} failed:\n${ran.stderr}`);
    console.log(ran.stdout.trim());
  }
  await withMain(state, (page) => page.reload({ waitUntil: "load" }));
}
