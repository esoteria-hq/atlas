// The IDs of Esoteria's desktop apps this build carries (esoteria-apps.json), for the installer to
// keep in the profile's key file
// (docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md).
import { readFileSync } from "node:fs";
import { isRecord, readJson } from "../../shared/narrow";

const NAMES = [
  "GOOGLE_DESKTOP_CLIENT_ID",
  "GOOGLE_DESKTOP_CLIENT_SECRET",
  "MS_DESKTOP_CLIENT_ID",
  "SLACK_DESKTOP_CLIENT_ID",
  "LINEAR_DESKTOP_CLIENT_ID",
  "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
] as const;

export type EsoteriaApps = Partial<Record<(typeof NAMES)[number], string>>;

/** The IDs `file` holds; none when there is no such file (a build without them) or it holds
 * something else. */
export function readEsoteriaApps(file: string): EsoteriaApps {
  let text: string;
  try {
    text = readFileSync(file, "utf8");
  } catch {
    return {};
  }
  const kept = readJson(text);
  if (!isRecord(kept)) return {};
  const apps: EsoteriaApps = {};
  for (const name of NAMES) {
    const value = kept[name];
    if (typeof value === "string" && value !== "") apps[name] = value;
  }
  return apps;
}
