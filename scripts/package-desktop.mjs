// Build a desktop release with its feed and commit identity sealed inside the signed package.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { existsSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { desktopIdentity } from "./desktop-identity.mjs";
import { esoteriaApps } from "./esoteria-apps.mjs";
import { artifactNames } from "./release-artifacts.mjs";
import { installerInclude, releaseFuses, windowsSigning } from "./windows-release.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const desktop = join(root, "desktop");
const require = createRequire(join(desktop, "package.json"));
const { build, Platform, Arch } = require("electron-builder");
const platform = process.platform;
const smoke = process.argv.includes("--smoke");
// Each computer a release is built on: the chips it builds on, the one it builds for (one Mac app
// for Apple chip and Intel alike; each Windows and Linux chip gets its own), how its
// release is code-signed from the settings given, its installer's files and its native helper. A Mac
// release is always signed; Windows is signed once its signing settings are given
// (windows-release.mjs), unsigned until then. Linux has no code signature and no helper yet
// (desktop/native/contract.md), so its app runs without Dictate's and Compose's keys.
const BUILDS = {
  darwin: {
    chips: ["arm64", "x64"], arch: () => "universal", builder: Platform.MAC, installer: ["install.sh", "install-unix"],
    sign: (env) => {
      for (const name of ["CSC_LINK", "CSC_KEY_PASSWORD", "APPLE_ID", "APPLE_APP_SPECIFIC_PASSWORD", "APPLE_TEAM_ID"]) if (!env[name]) throw new Error(`Missing release signing setting: ${name}`);
      return { signed: true };
    },
    helper: { make: () => execFileSync(join(desktop, "native/mac/build-universal.sh"), { stdio: ["ignore", "ignore", "inherit"] }), path: join(desktop, "native/mac/.build/universal/atlas-helper"), to: "atlas-helper" },
  },
  // A PC builds either chip's release (--arch=arm64 on an x64 PC): electron-builder fetches that
  // chip's Electron, the app has no native module of its own, and dotnet publishes the helper for
  // either. Only a PC of that chip can run the result, so the release builds each on its own.
  win32: {
    chips: ["x64", "arm64"], arch: (chip) => chip, builder: Platform.WINDOWS, installer: ["install.ps1", "install-windows"], sign: windowsSigning, buildsOtherChips: true,
    helper: { make: (chip) => execFileSync("dotnet", ["publish", join(desktop, "native/windows"), "-c", "Release", "-r", `win-${chip}`, "--self-contained", "true", "-p:PublishSingleFile=true", "-o", join(desktop, "native/windows/bin/publish")], { stdio: "inherit" }), path: join(desktop, "native/windows/bin/publish/atlas-helper.exe"), to: "atlas-helper.exe" },
  },
  linux: { chips: ["x64", "arm64"], arch: (chip) => chip, builder: Platform.LINUX, installer: ["install.sh", "install-unix"], sign: () => ({ signed: false }), helper: null },
};
const made = BUILDS[platform];
if (!made?.chips.includes(process.arch)) throw new Error("Build on a Mac, on an x64 or arm64 PC, or on x64 or arm64 Linux.");
const chip = process.argv.find((argument) => argument.startsWith("--arch="))?.slice("--arch=".length) ?? process.arch;
if (chip !== process.arch && !(made.buildsOtherChips && made.chips.includes(chip))) throw new Error(`This computer builds ${platform} ${process.arch}'s release, not ${chip}'s.`);
const arch = made.arch(chip);
const version = JSON.parse(readFileSync(join(desktop, "package.json"), "utf8")).version;
if (!/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.test(version)) throw new Error("Use a stable three-part desktop version.");
const git = (...args) => execFileSync("git", args, { cwd: root, encoding: "utf8" }).trim();
const commit = git("rev-parse", "HEAD");
if (!smoke && git("status", "--porcelain", "--", "desktop", "scripts/package-desktop.mjs", "scripts/desktop-identity.mjs", "scripts/esoteria-apps.mjs", "scripts/release-artifacts.mjs")) throw new Error("Commit desktop changes before building a release.");
const base = process.env.ATLAS_DESKTOP_UPDATE_URL;
if (!smoke && (!base || new URL(base).protocol !== "https:" || new URL(base).username || new URL(base).password || new URL(base).search || new URL(base).hash)) throw new Error("ATLAS_DESKTOP_UPDATE_URL must be an HTTPS feed base without credentials or query.");
const signing = smoke ? { signed: false } : made.sign(process.env);
made.helper?.make(chip);
if (made.helper && !existsSync(made.helper.path)) throw new Error("Build the release native helper first.");
const output = join(desktop, "dist", `${platform}-${arch}`);
if (existsSync(output) && readdirSync(output).length) throw new Error("Use a fresh desktop/dist directory for each release build.");
const resources = join(desktop, "dist", "identity");
mkdirSync(resources, { recursive: true });
// What's new in this version, as the developer reviewed it (scripts/release_notes.py writes it):
// a release refuses to build without it, or with notes the app would refuse, by the app's own
// rules (desktop/scripts/check-release-notes.ts, which says how to write them). It goes in the
// stamp, for this build's own Settings and first launch, and in the feed (releaseNotes), so an
// older Atlas shows it before it restarts.
if (!smoke) execFileSync("bun", ["scripts/check-release-notes.ts", "--release"], { cwd: desktop, stdio: "inherit" });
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
writeFileSync(join(resources, "esoteria-apps.json"), JSON.stringify(esoteriaApps(process.env)));
const nsisInclude = join(resources, "installer.nsh");
writeFileSync(nsisInclude, installerInclude({ version, commit }));
const names = artifactNames({ version, commit, platform, arch });
const config = {
  ...identity,
  extraMetadata: { desktopName: `${identity.appId}.desktop` },
  // pdfjs-dist's optional Node canvas is native and one chip's only; the window draws PDFs itself.
  // resources/: the menu bar's icon (main/tray.ts), without which its item draws empty.
  directories: { output }, asar: true, files: ["out/**/*", "resources/**/*", "package.json", "!**/node_modules/@napi-rs/**"],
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
    { from: join(desktop, "src/renderer/assets/fonts/PlusJakartaSans-OFL.txt"), to: "PlusJakartaSans-OFL.txt" },
    // The helper from its folder, filtered to it: electron-builder signs a Windows extra resource only
    // when it copies a folder, never one named file (fileMatcher.copyFiles).
    ...(made.helper ? [{ from: dirname(made.helper.path), to: ".", filter: [made.helper.to] }] : []), { from: join(resources, "atlas-release.json"), to: "atlas-release.json" }, { from: join(root, "cloud_computer/coding_agent/skills"), to: "coding-skills" }, ...made.installer.map((name) => ({ from: join(root, "scripts", name), to: name })), { from: join(resources, "esoteria-apps.json"), to: "esoteria-apps.json" }],
  forceCodeSigning: signing.signed, electronFuses: releaseFuses(platform, !smoke), releaseInfo: { releaseName: commit, ...(notes && { releaseNotes: JSON.stringify(notes) }) },
  artifactName: names.update,
  publish: smoke ? null : { provider: "generic", url: `${base.replace(/\/$/, "")}/stable/${platform}/${arch}/` },
  mac: {
    target: smoke ? ["dir"] : ["dmg", "zip"], category: "public.app-category.productivity",
    // The logo's tile, made by scripts/make_app_icon.py.
    icon: "build/icon.icns",
    // A smoke build is signed ad hoc ("-"): macOS ties a permission switch to a signature, so one
    // not signed at all shows its switch on in System Settings and never gets the permission. No
    // hardened runtime there: signed ad hoc, it refuses the app's own frameworks and won't open.
    hardenedRuntime: !smoke, notarize: !smoke, identity: smoke ? "-" : undefined,
    entitlements: "build/entitlements.mac.plist", entitlementsInherit: "build/entitlements.mac.plist",
    binaries: ["Contents/Resources/atlas-helper"],
    extendInfo: { NSMicrophoneUsageDescription: "Atlas uses the microphone for Dictate and Compose.", NSAudioCaptureUsageDescription: "Atlas captures meeting audio only after you choose to record.", NSAppleEventsUsageDescription: "Atlas uses Messages to send the texts and files you approve, Notes to read and add to your notes, and Mail to read your mail and save drafts.", NSContactsUsageDescription: "Atlas finds people in your Contacts when you ask, and names the people in your texts." },
  },
  // The DMG is signed here and notarized after the build (`notarizeDmg`); stapling changes its
  // bytes, so it stays out of latest-mac.yml, which Macs never update from.
  dmg: { artifactName: names.dmg, sign: !smoke, writeUpdateInfo: false },
  win: { target: smoke ? ["dir"] : ["nsis"], icon: "build/icon.png", ...signing.win },
  nsis: { include: nsisInclude, oneClick: true, perMachine: false, allowElevation: false, runAfterFinish: true, deleteAppDataOnUninstall: false },
  // The AppImage is both the download and what the app updates itself from (latest-linux.yml, or
  // latest-linux-arm64.yml), so a smoke build is one too, with no feed. syncDesktopName names the
  // menu entry for extraMetadata's desktopName, the window's WM_CLASS, so a desktop matches them.
  linux: { target: ["AppImage"], icon: "build/icon.png", category: "Office", synopsis: "Your sales agent", description: "Your sales agent", syncDesktopName: true },
  // The static AppImage runtime: the legacy one needs libfuse2, which Ubuntu 22.04 and later don't
  // install, so the AppImage wouldn't open there ("dlopen(): error loading libfuse.so.2").
  toolsets: { appimage: "1.0.3" },
};
await build({ projectDir: desktop, targets: made.builder.createTarget(undefined, Arch[arch]), config, publish: "never" });
const installer = platform === "darwin" && !smoke ? notarizeDmg(output) : undefined;
writeFileSync(join(output, "release.json"), JSON.stringify(installer ? { ...stamp, installer } : stamp));
console.log(`Built Atlas ${version} from ${commit} in ${output}`);

// The DMG notarized by Apple and its ticket stapled in, so the downloaded file itself opens with no
// "Apple cannot check it" warning, even offline; its name and digest for the publisher to check.
function notarizeDmg(directory) {
  const [name, ...others] = readdirSync(directory).filter((file) => file.endsWith(".dmg"));
  if (!name || others.length) throw new Error("Expected exactly one DMG to notarize.");
  const dmg = join(directory, name);
  execFileSync("xcrun", ["notarytool", "submit", dmg, "--apple-id", process.env.APPLE_ID, "--password", process.env.APPLE_APP_SPECIFIC_PASSWORD, "--team-id", process.env.APPLE_TEAM_ID, "--wait"], { stdio: "inherit" });
  execFileSync("xcrun", ["stapler", "staple", dmg], { stdio: "inherit" });
  const bytes = readFileSync(dmg);
  return { name, sha512: createHash("sha512").update(bytes).digest("base64"), size: bytes.length };
}
