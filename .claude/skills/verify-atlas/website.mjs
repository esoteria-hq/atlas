// verify-atlas's website run (`up --website`): the run's engine on a Unix socket, the real gateway
// in front of it on a local port (website-gateway.py: the website's build, a fake Google, Caddy's
// headers), and a clean headless Chrome at the website, signed out. The driver hands it its own
// helpers (`run`), so the run's processes and state are kept as every run's are.
import { existsSync, mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const DESKTOP = join(REPO, "desktop");
const TOKEN = "dev";

/** The website run: the engine on a Unix socket, the real gateway in front of it on a local port
 * (website-gateway.py: the website's build, a fake Google, Caddy's headers), and a clean headless
 * Chrome at the website, signed out. */
export async function startWebsite(state, dir, env, run) {
  const {
    step,
    background,
    freePort,
    waitFor,
    health,
    targets,
    isMain,
    writeState,
    fail,
    useWebsite,
  } = run;
  const logs = join(dir, "logs");
  if (run.build)
    step(
      "the website build",
      "bun",
      ["run", "--cwd", DESKTOP, "web:build"],
      process.env,
      join(logs, "build.log"),
    );
  const built = join(DESKTOP, "web", "dist");
  if (!existsSync(join(built, "web", "index.html")))
    fail(
      "no website build in desktop/web/dist; run up --website without --no-build",
    );
  // A Unix socket's path must fit in about 100 bytes, so it lives under /tmp.
  const sockets = mkdtempSync(join("/tmp", "atlas-verify-"));
  state.socket = join(sockets, "verify", "serve.sock");
  mkdirSync(dirname(state.socket), { recursive: true });
  state.enginePid = background(
    "uv",
    ["run", "atlas", "serve", "--uds", state.socket, "--profile", "verify"],
    env,
    join(logs, "engine.log"),
  );
  state.enginePort = await freePort();
  const keyFile = join(dir, "desktop-key");
  state.gatewayPid = background(
    "uv",
    [
      "run",
      "python",
      join(REPO, ".claude/skills/verify-atlas/website-gateway.py"),
      "--port",
      String(state.enginePort),
      "--sockets",
      sockets,
      "--state",
      join(dir, "gateway"),
      "--website",
      built,
      "--token",
      TOKEN,
      "--key-file",
      keyFile,
      "--plan",
      run.plan ?? "free",
    ],
    env,
    join(logs, "gateway.log"),
  );
  state.website = `http://localhost:${state.enginePort}`;
  useWebsite(state.website, null);
  writeState(dir, state);
  await waitFor("the gateway's key", async () => existsSync(keyFile), 60_000);
  state.key = readFileSync(keyFile, "utf8").trim();
  useWebsite(state.website, state.key);
  writeState(dir, state);
  // A user with no Plan yet (--plan none, guest, invited) gets 402 until it's built: the gateway
  // took the key.
  const reached = ["none", "guest", "invited"].includes(run.plan) ? [200, 402] : [200];
  await waitFor(
    "the engine behind the gateway",
    async () => reached.includes(await health(state.enginePort)),
    90_000,
  );
  state.cdpPort = await freePort();
  state.desktopPid = background(
    CHROME,
    [
      "--headless=new",
      `--remote-debugging-port=${state.cdpPort}`,
      `--user-data-dir=${join(dir, "chrome")}`,
      "--no-first-run",
      "--no-default-browser-check",
      "--window-size=1440,900",
      state.website,
    ],
    env,
    join(logs, "desktop.log"),
  );
  writeState(dir, state);
  await waitFor(
    "the website in Chrome",
    async () => (await targets(state.cdpPort)).some((t) => isMain(t.url)),
    60_000,
  );
}

const CHROME =
  process.env.CHROME ??
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
