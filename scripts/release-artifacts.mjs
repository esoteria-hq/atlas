// The names electron-builder gives a desktop release's files, as `artifactName` templates, and the
// feed it tells the app to update from.
const STABLE_VERSION = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;
const NIGHTLY_VERSION =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)-nightly\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?$/;

/** Computes the next patch's nightly prerelease version for `baseVersion` (`0.1.14` -> `0.1.15-nightly.YYYYMMDD.N`). */
export function nightlyVersion({ baseVersion, date, runNumber }) {
  const match = STABLE_VERSION.exec(baseVersion);
  if (!match) throw new Error(`Base version must be a stable three-part version, got "${baseVersion}".`);
  if (!/^\d{8}$/.test(date)) throw new Error(`Nightly date must be YYYYMMDD, got "${date}".`);
  const run = Number(runNumber);
  if (!Number.isInteger(run) || run < 1)
    throw new Error(`Nightly runNumber must be a positive integer, got "${runNumber}".`);
  return `${match[1]}.${match[2]}.${Number(match[3]) + 1}-nightly.${date}.${run}`;
}

/** Validates the packaged channel and version and whether release notes are required. */
export function releaseBuildSpec({
  packageVersion,
  versionOverride = "",
  channel = "stable",
  smoke = false,
}) {
  if (channel !== "stable" && channel !== "nightly")
    throw new Error(`ATLAS_DESKTOP_UPDATE_CHANNEL must be "stable" or "nightly", got "${channel}".`);
  const override = versionOverride ? String(versionOverride).trim() : "";
  const version = override || packageVersion;
  if (channel === "stable") {
    if (!STABLE_VERSION.test(version)) throw new Error("Use a stable three-part desktop version.");
    if (override && override !== packageVersion)
      throw new Error(`Stable version override "${override}" must match desktop/package.json "${packageVersion}".`);
  } else if (!NIGHTLY_VERSION.test(version)) {
    throw new Error(`Nightly builds require a nightly prerelease version (X.Y.Z-nightly.YYYYMMDD.N), got "${version}".`);
  }
  return { channel, version, requireReleaseNotes: !smoke && channel === "stable" };
}

// update: version, platform and chip only: electron-updater fetches the running version's blockmap
// by this name with its own version in place (Provider.getBlockMapFiles).
export function artifactNames({ version, commit, platform, arch }) {
  return {
    update: `Atlas-${version}-${platform}-${arch}.\${ext}`,
    dmg: `Atlas-${version}-${commit.slice(0, 12)}-${platform}-${arch}.\${ext}`,
  };
}

/** electron-builder's publish settings: the feed under the HTTPS `base` that this platform and chip's
 * builds update from (`ATLAS_DESKTOP_UPDATE_URL`), which a release must have. A smoke build has one
 * only when given: verify-atlas drives its update through the debugging port a release refuses. */
export function updateFeed({ base, release, platform, arch, channel = "stable" }) {
  if (channel !== "stable" && channel !== "nightly")
    throw new Error(`ATLAS_DESKTOP_UPDATE_CHANNEL must be "stable" or "nightly", got "${channel}".`);
  if (!release && !base) return null;
  const url = base ? new URL(base) : null;
  if (!url || url.protocol !== "https:" || url.username || url.password || url.search || url.hash)
    throw new Error("ATLAS_DESKTOP_UPDATE_URL must be an HTTPS feed base without credentials or query.");
  return { provider: "generic", url: `${base.replace(/\/$/, "")}/${channel}/${platform}/${arch}/` };
}
