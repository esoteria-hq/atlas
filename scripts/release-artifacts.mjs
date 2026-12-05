// The names electron-builder gives a desktop release's files, as electron-builder `artifactName`
// templates (`${ext}` left for it to fill).
//
// update: the payload the channel manifest lists, and its blockmap beside it. Version, platform
// and chip only: electron-updater fetches the running version's blockmap from this name with the
// running version put in place of the new one (Provider.getBlockMapFiles) when it saved none from
// an earlier update, so anything else in it, such as the commit, would name a file no release
// published and that update (a Windows install's first, a Mac's second) would download whole.
// The commit is in the manifest (releaseName) and in the package itself.
// dmg: the Mac's installer, which no update reads, keeps its commit: Atlas links the installer of
// the last version that started by this name (desktop/src/main/startups.ts).
export function artifactNames({ version, commit, platform, arch }) {
  return {
    update: `Atlas-${version}-${platform}-${arch}.\${ext}`,
    dmg: `Atlas-${version}-${commit.slice(0, 12)}-${platform}-${arch}.\${ext}`,
  };
}
