// verify-atlas's stand-in Mac for one Glance: Glances' own code from desktop/src/main/glances (the
// watcher, the connected accounts it follows and the outbox) run against a run's real engine over a
// connection of its own, as Compose's is, with a stand-in helper whose front window is the one
// named here. Glances need a Mac's native helper and Accessibility, which the Linux container has
// neither of; what the watcher does with the window it reads is as on a Mac. Prints the accounts it
// followed, the `[glances]` line and how many Glances wait unsent.
//
//   infra/verify-linux/verify exec bun .claude/skills/verify-atlas/glances-front-window.ts \
//     "Inbox (3) - someone@example.com - Gmail" "https://mail.google.com/mail/u/1/#inbox" "<text>"
//
// The window is Google Chrome's unless a bundle id and app name follow the text; a Mac app's
// window has no address, so its url is "":
//
//   … glances-front-window.ts "Inbox – someone@example.com" "" "<text>" com.apple.mail Mail
//
// ATLAS_HOME is the run's profile (`verify exec` sets it); its device.json must list
// `mac_glances`, and the app must have said so on the device line, or the engine refuses Glances.
import { randomUUID } from "node:crypto";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { followConnectedAccounts } from "../../../desktop/src/main/glances/app-accounts";
import { GlanceOutbox } from "../../../desktop/src/main/glances/outbox";
import { GlanceTally } from "../../../desktop/src/main/glances/tally";
import { GlanceWatcher, PAUSE_MS } from "../../../desktop/src/main/glances/watcher";
import { signInOf } from "../../../desktop/src/main/whose-sign-in";
import { EngineClient } from "../../../desktop/src/shared/engine-client";

const [
  title,
  url,
  text = "A page of the window in front",
  bundleId = "com.google.Chrome",
  app = "Google Chrome",
] = process.argv.slice(2);
const home = process.env["ATLAS_HOME"];
if (!home || !title || url === undefined) {
  console.error(
    "usage: ATLAS_HOME=<home> bun glances-front-window.ts <title> <url or \"\"> [text] [bundle id] [app]",
  );
  process.exit(2);
}
const client = JSON.parse(readFileSync(join(home, "client.json"), "utf8"));
const device = JSON.parse(readFileSync(join(home, "device.json"), "utf8"));
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const engine = new EngineClient({
  address: async () => ({
    url: `${String(client.server_url).replace(/\/+$/, "").replace(/^http/, "ws")}/ws`,
    token: String(client.token),
  }),
});
engine.start();
const accounts = followConnectedAccounts(engine);
const tally = new GlanceTally((line) => console.log(`[glances] ${line}`));
const directory = join(home, "glance-outbox");
const outbox = new GlanceOutbox({
  directory,
  line: engine,
  deviceId: () => String(device.device_id),
  switchedOn: () => true,
  signedIn: () =>
    signInOf({
      serverUrl: String(client.server_url).replace(/\/+$/, ""),
      token: String(client.token),
    }),
  tally,
});
const front = { ok: true, app, pid: 4242, bundle_id: bundleId, ...(url ? { url } : {}) };
const watcher = new GlanceWatcher({
  helper: {
    request: async (request) =>
      request.cmd === "window-text"
        ? { ...front, title, text, truncated: false }
        : { ok: true },
  },
  accessibility: async () => true,
  outbox,
  tally,
  ownPid: process.pid,
  now: Date.now,
  newId: randomUUID,
  platform: "darwin",
  pressing: () => false,
  accounts: accounts.current,
});

for (let waited = 0; engine.state !== "open"; waited += 100) {
  if (waited > 30_000) throw new Error("the run's engine never answered");
  await sleep(100);
}
// The first `connection.list` answers within a moment of the connection opening.
await sleep(1_000);
const followed = [...accounts.current()].map(([app, own]) => [app, [...own]]);
console.log(`connected accounts: ${JSON.stringify(followed)}`);
watcher.switched(true);
await sleep(PAUSE_MS + 1_000);
watcher.switched(false);
await outbox.send();
tally.report();
const waiting = existsSync(directory)
  ? readdirSync(directory, { withFileTypes: true }).filter((each) => each.isFile()).length
  : 0;
console.log(`waiting unsent in the outbox: ${waiting}`);
accounts.stop();
engine.close();
process.exit(0);
