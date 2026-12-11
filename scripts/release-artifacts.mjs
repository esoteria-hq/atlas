// The names electron-builder gives a desktop release's files, as `artifactName` templates, and the
// feed it tells the app to update from.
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
