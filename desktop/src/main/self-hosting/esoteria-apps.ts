// The IDs of Esoteria's desktop apps for Google, Microsoft, Slack, Linear and GitHub this build
// carries (esoteria-apps.json, which scripts/package-desktop.mjs writes from the release's
// secrets), for the installer to keep in the profile's key file so the engine on this computer
// signs in through them
// (docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md), and offered to
// the Self-hosted Atlas the app connects to, which keeps those it holds none of
// (docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md).
// Nothing here logs one.
import { readFileSync } from "node:fs";
import type { BuiltInAppKey } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { isRecord, readJson } from "../../shared/narrow";
import type { Connection } from "../connection";

const NAMES = [
  "GOOGLE_DESKTOP_CLIENT_ID",
  "GOOGLE_DESKTOP_CLIENT_SECRET",
  "MS_DESKTOP_CLIENT_ID",
  "SLACK_DESKTOP_CLIENT_ID",
  "LINEAR_DESKTOP_CLIENT_ID",
  "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
] as const satisfies readonly BuiltInAppKey[];

/** Each ID the build carries, by the name the installer and the engine read it under. */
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

/** Offers `apps` to the Self-hosted Atlas `engine` reaches each time its socket opens, and at once
 * when it is open already; an Atlas that refuses or doesn't answer is offered them again at the
 * next opening, with a line in the desktop's log. Esoteria's server, and a build that carries
 * none, are offered nothing. */
export function offerEsoteriaApps({
  engine,
  apps,
  connection,
  log,
}: {
  engine: Pick<EngineClient, "state" | "onState" | "once">;
  apps: EsoteriaApps;
  connection: () => Connection | null;
  /** A line for the desktop's log, never with an ID. */
  log: (line: string) => void;
}): void {
  const offered = NAMES.flatMap((name) => {
    const value = apps[name];
    return value ? [{ name, value }] : [];
  });
  if (offered.length === 0) return;
  const offer = (state: string) => {
    if (state === "open" && connection()?.selfHosted)
      void engine
        .once("connector.built_in.offer", { apps: offered })
        .catch(() =>
          log("[main] Atlas didn't take the built-in apps offered; offering again next time"),
        );
  };
  engine.onState(offer);
  offer(engine.state);
}
