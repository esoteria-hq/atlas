// The names electron-builder gives a desktop release's files, as `artifactName` templates.
// update: version, platform and chip only: electron-updater fetches the running version's blockmap
// by this name with its own version in place (Provider.getBlockMapFiles).
export function artifactNames({ version, commit, platform, arch }) {
  return {
    update: `Atlas-${version}-${platform}-${arch}.\${ext}`,
    dmg: `Atlas-${version}-${commit.slice(0, 12)}-${platform}-${arch}.\${ext}`,
  };
}
