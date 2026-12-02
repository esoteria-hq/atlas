// Who a desktop build is to macOS: only Esoteria's signed release is Atlas; any other build, even
// one signed by hand later, is Atlas Dev (its app's folder too, which Finder and System Settings
// show), so its permission switches are never mistaken for Atlas's
// (docs/specs/2026-10-10-desktop-updates-and-releases.md).
export function desktopIdentity(release) {
  return release
    ? { appId: "ai.esoteria.atlas", productName: "Atlas", executableName: "Atlas" }
    : { appId: "ai.esoteria.atlas.dev", productName: "Atlas Dev", executableName: "Atlas Dev" };
}
