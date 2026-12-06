// The IDs of Esoteria's desktop apps a desktop build carries, from its environment, never this
// repository (docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md).
const NAMES = [
  "GOOGLE_DESKTOP_CLIENT_ID",
  "GOOGLE_DESKTOP_CLIENT_SECRET",
  "MS_DESKTOP_CLIENT_ID",
  "SLACK_DESKTOP_CLIENT_ID",
  "LINEAR_DESKTOP_CLIENT_ID",
  "ATLAS_GITHUB_DESKTOP_CLIENT_ID",
];

/** Each ID `env` holds, by name; none for a build without them. An ID scripts/install.sh would
 * leave out of keys.env throws, naming it but never showing it. */
export function esoteriaApps(env) {
  const apps = {};
  for (const name of NAMES) {
    const value = env[name];
    if (!value) continue;
    if (!/^[A-Za-z0-9._~-]+$/.test(value)) throw new Error(`${name} holds characters a key file can't: check the secret.`);
    apps[name] = value;
  }
  return apps;
}
