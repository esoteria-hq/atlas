// The Electron fuses a desktop build gets (package-desktop.mjs sets them, check-desktop-fuses.mjs
// reads them back from a packaged app).

/** The fuses a build gets, or null for Electron's defaults: every release turns off running Atlas
 * as Node, Node's options and inspector, and loads only its app.asar, checked against its digest
 * on a Mac and Windows (Linux's Electron ignores the integrity fuse); a smoke build stays open for
 * verify-atlas, which drives it through Chromium's debugging port. */
export function releaseFuses(release) {
  if (!release) return null;
  return {
    runAsNode: false,
    enableNodeOptionsEnvironmentVariable: false,
    enableNodeCliInspectArguments: false,
    onlyLoadAppFromAsar: true,
    enableEmbeddedAsarIntegrityValidation: true,
  };
}
