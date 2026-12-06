// Checks a packaged Atlas's Electron fuses against what its release should have
// (windows-release.mjs, releaseFuses), read from the binary itself, as the release workflow's
// package check does.
//   node scripts/check-desktop-fuses.mjs <Atlas.exe, Atlas.app or Linux's Atlas> <platform>
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { releaseFuses } from "./windows-release.mjs";

const require = createRequire(join(resolve(dirname(fileURLToPath(import.meta.url)), "..", "desktop"), "package.json"));
const { getCurrentFuseWire, FuseV1Options } = require("@electron/fuses");
const { FuseState } = require("@electron/fuses/dist/constants");
const [app, platform] = process.argv.slice(2);
if (!app || !platform) throw new Error("Usage: check-desktop-fuses.mjs <app> <platform>");
const wanted = releaseFuses(platform, true) ?? {};
const wire = await getCurrentFuseWire(app);
const wrong = Object.entries(wanted).filter(([name, on]) => {
  const fuse = FuseV1Options[name[0].toUpperCase() + name.slice(1)];
  return wire[fuse] !== (on ? FuseState.ENABLE : FuseState.DISABLE);
});
if (wrong.length) throw new Error(`Fuses not as a release sets them: ${wrong.map(([name, on]) => `${name} should be ${on ? "on" : "off"}`).join(", ")}`);
console.log(`${app}: ${Object.entries(wanted).map(([name, on]) => `${name} ${on ? "on" : "off"}`).join(", ") || "Electron's default fuses"}`);
