// The names electron-builder gives a desktop release's files, as electron-builder `artifactName`
// templates (`${ext}` left for it to fill).
export function artifactNames({ version, commit, platform, arch }) {
  const named = `Atlas-${version}-${commit.slice(0, 12)}-${platform}-${arch}.\${ext}`;
  return { update: named, dmg: named };
}
