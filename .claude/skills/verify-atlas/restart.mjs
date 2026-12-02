// `restart engine|app`: stop one half of a run and start it again on the same profile, as after
// the user's computer or Atlas's server restarted: the engine on its own port (the app reconnects
// by itself), or the app on a new DevTools port (its profile, sign-in and window state kept). The
// app quits as the system asks it to (`quitApp`), so its own quit runs.
import { join, resolve } from "node:path";
import { profileVaultKey, runEnvironment } from "./fixture-modes.mjs";
import { installerRunEnvironment } from "./installed.mjs";
import { quitApp, stopGroup } from "./processes.mjs";

const SKILL = resolve(import.meta.dirname);

/** The engine's command line (`uv` arguments) for a run: a fixture's engine, a cloud-bound one,
 * or `atlas serve`. */
export function engineArgs({ port, fixture, fixtures, binding }) {
  if (binding)
    return [
      "run",
      "python",
      join(SKILL, "cloud-engine.py"),
      "--port",
      String(port),
      "--binding",
      binding,
    ];
  if (fixture)
    return [
      "run",
      "python",
      join(SKILL, fixtures[fixture]),
      "--port",
      String(port),
    ];
  return ["run", "atlas", "serve", "--port", String(port)];
}

/** The environment `restart` starts the run `state`'s halves with: a run whose engine the
 * installer set up gets its app's as `up` gave it; a throwaway run gets the key file's model key
 * (`keyFile`, the developer's by default) and the profile's own Vault key. */
export function restartEnvironment(state, { repo, keyFile }) {
  if (state.installed || state.firstLaunch) return installerRunEnvironment(state);
  const { env } = runEnvironment({ repo, home: state.home, fixture: state.fixture, keyFile });
  delete env.ELECTRON_RENDERER_URL;
  env.ATLAS_VAULT_KEY = profileVaultKey(state.home);
  return env;
}

/** Restarts `which` half of the run `state` (`env` is the environment `up` gave it). */
export async function restart(which, state, env, run) {
  const {
    background,
    whileAlive,
    health,
    startDesktop,
    relaunched,
    writeState,
    fail,
    fixtures,
  } = run;
  if (state.website || state.kept !== undefined || state.binding || ((state.installed || state.firstLaunch) && which === "engine"))
    fail(
      "restart is for a throwaway desktop run (no --website, --keep or --cloud-binding); an --installed or first-launch run's engine is its service's",
    );
  const logs = join(state.dir, "logs");
  if (which === "engine") {
    await stopGroup(state.enginePid);
    const args = engineArgs({
      port: state.enginePort,
      fixture: state.fixture,
      fixtures,
    });
    state.enginePid = background("uv", args, env, join(logs, "engine.log"));
    writeState(state.dir, state);
    await whileAlive(
      "the engine",
      state.enginePid,
      join(logs, "engine.log"),
      async () => (await health(state.enginePort)) === 200,
    );
    console.log(
      `engine restarted on 127.0.0.1:${state.enginePort} (pid ${state.enginePid})`,
    );
  } else if (which === "app") {
    await quitApp(state.desktopPid);
    for (const pid of relaunched(state)) await quitApp(pid);
    await startDesktop(state, state.dir, env, true);
    console.log(
      `app restarted, DevTools ${state.cdpPort} (pid ${state.desktopPid})`,
    );
  } else fail("restart takes engine or app");
}
