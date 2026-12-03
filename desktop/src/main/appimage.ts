// Whether this Atlas runs from its own AppImage, the only Linux install that updates itself
// (docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md).
import { sep } from "node:path";

/** The AppImage Atlas runs from, or null. The AppImage runtime sets APPIMAGE and mounts the image
 * at APPDIR; APPIMAGE alone can be left over from another AppImage that started this one (a
 * terminal or editor running as one), so the running program must sit inside APPDIR too. */
export function ownAppImage(
  env: Readonly<Record<string, string | undefined>>,
  execPath: string,
): string | null {
  const image = env["APPIMAGE"];
  const mount = env["APPDIR"];
  if (!image || !mount) return null;
  return execPath.startsWith(mount.endsWith(sep) ? mount : mount + sep) ? image : null;
}
