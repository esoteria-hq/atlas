// Who a desktop build is to macOS: only Esoteria's signed release is Atlas, any other Atlas Dev
// (docs/specs/2026-10-10-desktop-updates-and-releases.md).
export function desktopIdentity(release) {
  return release
    ? { appId: "ai.esoteria.atlas", productName: "Atlas", executableName: "Atlas" }
    : { appId: "ai.esoteria.atlas.dev", productName: "Atlas Dev", executableName: "Atlas Dev" };
}
