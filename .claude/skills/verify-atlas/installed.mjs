// `up --installed <profile>`: the built app on a profile scripts/install.sh made, against the engine
// its service runs. The run makes and deletes nothing of the profile and starts no engine: it reads
// client.json for the engine's address and token, and leaves that file as the installer wrote it.
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

/** The installed profile's engine (its port and token), or why a run can't use it. */
export function installedEngine(folder) {
  const home = resolve(folder);
  const file = join(home, "client.json");
  if (!existsSync(file)) return { refused: `${file} doesn't exist: run scripts/install.sh first` };
  const client = JSON.parse(readFileSync(file, "utf8"));
  const address = /^http:\/\/127\.0\.0\.1:(\d+)$/.exec(client.server_url ?? "");
  if (client.self_hosted !== true || !address || typeof client.token !== "string")
    return { refused: `${file} isn't a self-hosted profile's on 127.0.0.1` };
  return { home, port: Number(address[1]), token: client.token };
}

/** The app's environment on a run whose engine the installer set up (`--installed`, a first
 * launch): the shell's with ATLAS_HOME the run's profile. It reads no key file and writes nothing
 * into the profile, which on an --installed run is the user's own. */
export function installerRunEnvironment({ home, developerOff }) {
  const env = { ...process.env, ATLAS_HOME: home };
  delete env.ELECTRON_RENDERER_URL;
  if (developerOff) env.ATLAS_DEVELOPER = "0";
  return env;
}

/** Starts the run's app on the installed profile; `run` holds the driver's own steps. */
export async function upInstalled({ folder, id, dir, developerOff, run }) {
  const engine = installedEngine(folder);
  if (engine.refused) run.fail(engine.refused);
  run.useKey(engine.token);
  if ((await run.health(engine.port)) !== 200)
    run.fail(`the installed engine doesn't answer on 127.0.0.1:${engine.port}`);
  const state = {
    id,
    home: engine.home,
    installed: true,
    key: engine.token,
    enginePort: engine.port,
    developerOff,
  };
  run.writeState(dir, state);
  writeFileSync(run.latest, id);
  await run.building;
  await run.startDesktop(state, dir, installerRunEnvironment(state));
  console.log(`run ${id}: installed engine 127.0.0.1:${engine.port}, desktop DevTools ${state.cdpPort}`);
  console.log(`profile ${engine.home} (the installer's; \`down\` keeps it)`);
}
