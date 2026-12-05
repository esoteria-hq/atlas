// `up --first-launch`: the built app on a profile that was never set up (no client.json, not
// onboarded) and no engine, as a Mac's first launch finds it: Welcome, whose Run on this Mac (or a
// sign-in) runs scripts/install.sh into the run's profile. Once it has, the
// run reads the engine's address and token from the client.json the installer wrote, as
// `--installed` does. `down` removes what the installer set up (its service, code and the profile,
// with `install.sh --uninstall --remove-data`), so run it only where that is throwaway: a container
// with systemd, or a Mac with no Atlas installed and ATLAS_INSTALL_DIR pointed at a throwaway place.
import { spawnSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { installedEngine, installerRunEnvironment } from "./installed.mjs";

/** Starts the run's app on an empty profile; `run` holds the driver's own steps. */
export async function upFirstLaunch({ id, dir, flags, run }) {
  if (flags.fixture || flags.website || flags.keep !== undefined || flags["cloud-binding"])
    run.fail("--first-launch sets Atlas up with the installer: no fixture, --website, --keep or binding");
  const home = join(dir, "home");
  run.runFolders(dir, process.env.ATLAS_VERIFY_SHARED);
  mkdirSync(home, { recursive: true });
  const building = run.build().catch(() => run.fail("the desktop build failed"));
  const state = { id, home, firstLaunch: true, developerOff: flags["as-rep"] }; // allow-word: rep - the flag's name
  run.writeState(dir, state);
  writeFileSync(run.latest, id);
  await building;
  // The app hands ATLAS_HOME to the installer, and ATLAS_INSTALL_FROM (a branch's folder, since
  // the public source is private) when the shell set it.
  await run.startDesktop(state, dir, installerRunEnvironment(state));
  console.log(`run ${id}: first launch, no engine yet, desktop DevTools ${state.cdpPort}`);
  console.log(
    `profile ${home}; installs from ${process.env.ATLAS_INSTALL_FROM ?? "the installer's default source"}`,
  );
}

/** `doctor` before the installer has run: only the app to check. */
export function doctorBeforeInstall(mainOpen) {
  console.log(`${mainOpen ? "ok  " : "FAIL"} main window open from the built app (not bun run dev)`);
  console.log("note no engine yet: the first launch hasn't set Atlas up on this computer");
  if (!mainOpen) process.exit(1);
}

/** The installed engine of a first-launch run (its port and token), or null before the installer
 * wrote client.json. */
export function firstLaunchEngine(state) {
  if (!existsSync(join(state.home, "client.json"))) return null;
  const engine = installedEngine(state.home);
  return engine.refused ? null : engine;
}

/** Removes what the run's installer set up, with the installer's own uninstall; says what it did. */
export function uninstallFirstLaunch(state, repo) {
  if (!firstLaunchEngine(state)) return "nothing was installed";
  const done = spawnSync(
    "bash",
    [join(repo, "scripts", "install.sh"), "--uninstall", "--remove-data"],
    { env: { ...process.env, ATLAS_HOME: state.home }, encoding: "utf8" },
  );
  return done.status === 0
    ? "the installer's service, code and profile removed"
    : `the uninstall exited ${done.status}: ${readTail(done.stderr)}`;
}

const readTail = (text) => (text ?? "").trim().split("\n").slice(-3).join(" / ");
