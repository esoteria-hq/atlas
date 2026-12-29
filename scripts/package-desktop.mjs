// Build a desktop release with its feed and commit identity sealed inside the signed package.
import { execFileSync, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { desktopIdentity } from "./desktop-identity.mjs";
import { esoteriaApps } from "./esoteria-apps.mjs";
import { artifactNames, releaseBuildSpec, updateFeed } from "./release-artifacts.mjs";
import { releaseFuses } from "./desktop-fuses.mjs";
import { installerInclude, windowsSigning } from "./windows-release.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const desktop = join(root, "desktop");
const require = createRequire(join(desktop, "package.json"));
const { build, Platform, Arch } = require("electron-builder");
const platform = process.platform;
const smoke = process.argv.includes("--smoke");
const withBuild = process.argv.includes("--with-build");

function spawnChecked(command, args = [], options = {}) {
  return new Promise((resolvePromise, reject) => {
    const child = spawn(command, args, options);
    child.once("error", reject);
    child.once("close", (code, signal) => {
      if (code === 0) resolvePromise();
      else reject(new Error(`${command} failed (${signal ?? code})`));
    });
  });
}
// Each computer a release is built on: the chips it builds on, the one it builds for (one Mac app
// for Apple chip and Intel alike; each Windows and Linux chip gets its own), how its
// release is code-signed from the settings given, its installer's files and its native helper. A Mac
// release is always signed; Windows is signed once its signing settings are given
// (windows-release.mjs), unsigned until then. Linux has no code signature, and carries its X11 +
// AT-SPI2 helper (desktop/native/linux/) for driving desktop apps.
const BUILDS = {
  darwin: {
    chips: ["arm64", "x64"], arch: () => "universal", builder: Platform.MAC, installer: ["install.sh", "install-unix"],
    sign: (env) => {
      for (const name of ["CSC_LINK", "CSC_KEY_PASSWORD", "APPLE_ID", "APPLE_APP_SPECIFIC_PASSWORD", "APPLE_TEAM_ID"]) if (!env[name]) throw new Error(`Missing release signing setting: ${name}`);
      return { signed: true };
    },
    helper: { make: () => spawnChecked(join(desktop, "native/mac/build-universal.sh"), [], { stdio: ["ignore", "ignore", "inherit"] }), path: join(desktop, "native/mac/.build/universal/atlas-helper"), to: "atlas-helper" },
  },
  // A PC builds either chip's release; only a PC of that chip can run it, so each builds its own.
  win32: {
    chips: ["x64", "arm64"], arch: (chip) => chip, builder: Platform.WINDOWS, installer: ["install.ps1", "install-windows"], sign: windowsSigning, buildsOtherChips: true,
    helper: { make: (chip) => spawnChecked("dotnet", ["publish", join(desktop, "native/windows"), "-c", "Release", "-r", `win-${chip}`, "--self-contained", "true", "-p:PublishSingleFile=true", "-o", join(desktop, "native/windows/bin/publish")], { stdio: "inherit" }), path: join(desktop, "native/windows/bin/publish/atlas-helper.exe"), to: "atlas-helper.exe" },
  },
  linux: {
    chips: ["x64", "arm64"], arch: (chip) => chip, builder: Platform.LINUX, installer: ["install.sh", "install-unix"], sign: () => ({ signed: false }),
    helper: { make: () => spawnChecked(join(desktop, "native/linux/build.sh"), [], { stdio: ["ignore", "ignore", "inherit"] }), path: join(desktop, "native/linux/atlas-helper"), to: "atlas-helper" },
  },
};
const made = BUILDS[platform];
if (!made?.chips.includes(process.arch)) throw new Error("Build on a Mac, on an x64 or arm64 PC, or on x64 or arm64 Linux.");
const chip = process.argv.find((argument) => argument.startsWith("--arch="))?.slice("--arch=".length) ?? process.arch;
if (chip !== process.arch && !(made.buildsOtherChips && made.chips.includes(chip))) throw new Error(`This computer builds ${platform} ${process.arch}'s release, not ${chip}'s.`);
const arch = made.arch(chip);
const packageVersion = JSON.parse(readFileSync(join(desktop, "package.json"), "utf8")).version;
const { channel, version, requireReleaseNotes } = releaseBuildSpec({
  packageVersion,
  versionOverride: process.env.ATLAS_DESKTOP_VERSION || "",
  channel: process.env.ATLAS_DESKTOP_UPDATE_CHANNEL || "stable",
  smoke,
});
const git = (...args) => execFileSync("git", args, { cwd: root, encoding: "utf8" }).trim();
const commit = git("rev-parse", "HEAD");
if (!smoke && git("status", "--porcelain", "--", "desktop", "scripts/package-desktop.mjs", "scripts/desktop-identity.mjs", "scripts/desktop-fuses.mjs", "scripts/esoteria-apps.mjs", "scripts/release-artifacts.mjs", "scripts/windows-release.mjs", "scripts/install.sh", "scripts/install.ps1", "scripts/install-unix", "scripts/install-windows")) throw new Error("Commit desktop changes before building a release.");
const feed = updateFeed({ base: process.env.ATLAS_DESKTOP_UPDATE_URL, release: !smoke, platform, arch, channel });
const signing = smoke ? { signed: false } : made.sign(process.env);
const output = join(desktop, "dist", `${platform}-${arch}`);
if (existsSync(output) && readdirSync(output).length) throw new Error("Use a fresh desktop/dist directory for each release build.");
// The release notes scripts/release_notes.py writes: a stable release refuses to build without them.
if (requireReleaseNotes) execFileSync("bun", ["scripts/check-release-notes.ts", "--release"], { cwd: desktop, stdio: "inherit" });
// Overlap the JS bundle build (`bun run build`) with the platform's native helper build.
const prep = [];
if (withBuild) prep.push(spawnChecked("bun", ["run", "build"], { cwd: desktop, stdio: "inherit" }));
if (made.helper) prep.push(made.helper.make(chip));
await Promise.all(prep);
if (made.helper && !existsSync(made.helper.path)) throw new Error("Build the release native helper first.");
const resources = join(desktop, "dist", "identity");
mkdirSync(resources, { recursive: true });
const notesFile = join(desktop, "release-notes", `${version}.json`);
const notes = existsSync(notesFile) ? JSON.parse(readFileSync(notesFile, "utf8")) : null;
// builtAt: when this build was made, so it knows when it is past the most a build may age
// (MAX_BUILD_AGE_DAYS in src/shared/client-version.ts).
// release: a build a release may carry, never a smoke build; signed: code-signed, which Linux isn't
// and Windows is once its signing settings are given. appId: the id Windows knows the app by, which
// main gives its process, so its notifications and windows are the installer's shortcut's.
const identity = desktopIdentity(!smoke);
const stamp = { version, commit, platform, arch, release: !smoke, signed: signing.signed, builtAt: new Date().toISOString(), notes, appId: identity.appId };
writeFileSync(join(resources, "atlas-release.json"), JSON.stringify(stamp));
// Inside app.asar, whose digest covers it, so only the build decides whether it is a smoke build that
// opens the debugging port verify-atlas drives (src/main/release-debugging.ts).
writeFileSync(join(desktop, "out", "build.json"), JSON.stringify({ release: !smoke }));
writeFileSync(join(resources, "esoteria-apps.json"), JSON.stringify(esoteriaApps(process.env)));
const nsisInclude = join(resources, "installer.nsh");
writeFileSync(nsisInclude, installerInclude({ version, commit }));
const names = artifactNames({ version, commit, platform, arch });
const config = {
  ...identity,
  protocols: [{ name: "Atlas", schemes: ["atlas"] }],
  extraMetadata: { version, desktopName: `${identity.appId}.desktop` },
  // Channels live in separate feed folders (/stable/ vs /nightly/), so keep latest-*.yml names.
  detectUpdateChannel: false,
  // pdfjs-dist's optional Node canvas is native and one chip's only; the window draws PDFs itself.
  // tree-sitter-bash is loaded only as WASM via web-tree-sitter; its native prebuilds break macOS universal packaging.
  // resources/: the menu bar's icon (main/tray.ts), without which its item draws empty.
  directories: { output }, asar: true, npmRebuild: false, files: ["out/**/*", "resources/**/*", "package.json", "!**/node_modules/@napi-rs/**", "!**/node_modules/tree-sitter-bash/prebuilds/**", "!**/node_modules/tree-sitter-bash/build/**", "!**/node_modules/tree-sitter-bash/bindings/**", "!**/node_modules/tree-sitter-bash/src/**", "!**/node_modules/tree-sitter-bash/binding.gyp"],
  // coding-skills: Atlas's coding agent's coding skills, which a coding job on a Mac is given
  // (src/main/coding-jobs/skills.ts), the cloud computer's own folder rather than a copy.
  // install.sh with its steps beside it (install-unix/), or install.ps1 on Windows with its own
  // (install-windows/): the installer a first launch runs to set Atlas up on this computer
  // (src/main/self-hosting/index.ts), this same commit's, so the app never fetches a script;
  // Windows's uninstaller runs it to remove the engine (windows-release.mjs).
  // esoteria-apps.json: the IDs of Esoteria's desktop apps the installer keeps for the engine
  // (scripts/esoteria-apps.mjs), none in a build without them.
  extraResources: [
    ...["LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"].map(name => ({ from: join(root, name), to: name })),
    // Hanken Grotesk's licence goes with it: a build carries it when Satoshi couldn't be fetched.
    ...(!readdirSync(join(desktop, "out/renderer/assets")).some((name) => /^satoshi-\d+.*\.woff2$/.test(name))
      ? [{ from: join(desktop, "src/renderer/assets/fonts/HankenGrotesk-OFL.txt"), to: "HankenGrotesk-OFL.txt" }]
      : []),
    // The helper from its folder, filtered to it: electron-builder signs a Windows extra resource only
    // when it copies a folder, never one named file (fileMatcher.copyFiles).
    ...(made.helper ? [{ from: dirname(made.helper.path), to: ".", filter: [made.helper.to] }] : []), { from: join(resources, "atlas-release.json"), to: "atlas-release.json" }, { from: join(root, "cloud_computer/coding_agent/skills"), to: "coding-skills" }, ...made.installer.map((name) => ({ from: join(root, "scripts", name), to: name })), { from: join(resources, "esoteria-apps.json"), to: "esoteria-apps.json" }],
  forceCodeSigning: signing.signed, electronFuses: releaseFuses(!smoke), releaseInfo: { releaseName: commit, ...(notes && { releaseNotes: JSON.stringify(notes) }) },
  artifactName: names.update,
  publish: feed,
  mac: {
    // Build only the signed DMG in pass 1, notarize the DMG once (which notarizes both the DMG and
    // Atlas.app inside it), staple both, then package the stapled Atlas.app into the updater zip.
    target: smoke ? ["dir"] : ["dmg"], category: "public.app-category.productivity",
    // The logo's tile, made by scripts/make_app_icon.py.
    icon: "build/icon.icns",
    // A smoke build is signed ad hoc: macOS ties a permission switch to a signature.
    // No hardened runtime ad hoc: macOS would refuse the app's own frameworks and not open it.
    hardenedRuntime: !smoke, notarize: false, identity: smoke ? "-" : undefined,
    entitlements: "build/entitlements.mac.plist", entitlementsInherit: "build/entitlements.mac.plist",
    binaries: ["Contents/Resources/atlas-helper"],
    extendInfo: { NSMicrophoneUsageDescription: "Atlas uses the microphone for Dictate and Compose.", NSAudioCaptureUsageDescription: "Atlas captures meeting audio only after you choose to record.", NSAppleEventsUsageDescription: "Atlas uses Messages to send the texts and files you approve, Notes to read and add to your notes, and Mail to read your mail and save drafts.", NSContactsUsageDescription: "Atlas finds people in your Contacts when you ask, and names the people in your texts." },
  },
  // Stapling changes the DMG's bytes, so it stays out of latest-mac.yml.
  dmg: { artifactName: names.dmg, sign: !smoke, writeUpdateInfo: false },
  win: { target: smoke ? ["dir"] : ["nsis"], icon: "build/icon.png", ...signing.win },
  nsis: { include: nsisInclude, oneClick: true, perMachine: false, allowElevation: false, runAfterFinish: true, deleteAppDataOnUninstall: false },
  // The AppImage is both the download and what the app updates itself from (latest-linux.yml).
  linux: { target: ["AppImage"], icon: "build/icon.png", category: "Office", synopsis: "Your AI agent", description: "Your AI agent", syncDesktopName: true },
  // The static AppImage runtime: the legacy one needs libfuse2, which Ubuntu 22.04 and later lack.
  toolsets: { appimage: "1.0.3" },
};
// electron-builder's normalizeFiles mutates config.files in place with null slots, so clone before
// each build() call so pass 2 (prepackaged zip) receives a clean config.
await build({ projectDir: desktop, targets: made.builder.createTarget(undefined, Arch[arch]), config: structuredClone(config), publish: "never" });
let installer;
if (platform === "darwin" && !smoke) {
  const appPath = join(output, `mac-${arch}`, `${identity.productName}.app`);
  installer = await notarizeMacRelease(output, appPath);
  // Package the signed and stapled app bundle into the auto-updater zip, blockmap, and latest-mac.yml.
  const zipConfig = structuredClone(config);
  zipConfig.forceCodeSigning = false;
  zipConfig.mac = { ...zipConfig.mac, target: ["zip"], notarize: false, identity: null };
  await build({
    projectDir: desktop,
    prepackaged: appPath,
    targets: Platform.MAC.createTarget(["zip"], Arch[arch]),
    config: zipConfig,
    publish: "never",
  });
}
writeFileSync(join(output, "release.json"), JSON.stringify(installer ? { ...stamp, installer } : stamp));
console.log(`Built Atlas ${version} from ${commit} in ${output}`);

// Submit the signed DMG to Apple once so both the DMG and the nested Atlas.app receive tickets,
// staple both concurrently, and return the stapled DMG's name and digest for the publisher to check.
async function notarizeMacRelease(directory, appPath) {
  const [name, ...others] = readdirSync(directory).filter((file) => file.endsWith(".dmg"));
  if (!name || others.length) throw new Error("Expected exactly one DMG to notarize.");
  if (!existsSync(appPath)) throw new Error(`Expected packaged Mac app at ${appPath}.`);
  const dmg = join(directory, name);
  execFileSync("xcrun", ["notarytool", "submit", dmg, "--apple-id", process.env.APPLE_ID, "--password", process.env.APPLE_APP_SPECIFIC_PASSWORD, "--team-id", process.env.APPLE_TEAM_ID, "--wait"], { stdio: "inherit" });
  await Promise.all([
    spawnChecked("xcrun", ["stapler", "staple", dmg], { stdio: "inherit" }),
    spawnChecked("xcrun", ["stapler", "staple", appPath], { stdio: "inherit" }),
  ]);
  const bytes = readFileSync(dmg);
  return { name, sha512: createHash("sha512").update(bytes).digest("base64"), size: bytes.length };
}
