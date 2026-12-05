// Where the packaged Windows helper unpacks itself, told to each start of the helper and to no
// other program main starts.
import { win32 } from "node:path";

/** Where the packaged Windows helper unpacks itself at its first start (AtlasHelper.csproj): a
 * folder in the app's own resources, which an update or uninstall replaces. .NET's default,
 * %TEMP%\.net, kept each build's 155 MB copy after the app was gone. Per-user installs only
 * (package-desktop.mjs, perMachine: false): Program Files wouldn't be writable. */
export function helperUnpacksTo(
  platform: NodeJS.Platform,
  packaged: boolean,
  resources: string,
): Record<string, string> {
  return platform === "win32" && packaged
    ? { DOTNET_BUNDLE_EXTRACT_BASE_DIR: win32.join(resources, "helper") }
    : {};
}

let unpacksTo: Record<string, string> = {};

/** Set once as Atlas starts (index.ts), from `helperUnpacksTo`. */
export function unpackHelperAt(where: Record<string, string>): void {
  unpacksTo = where;
}

/** The environment every start of the helper runs with (keys, meetings, passkeys): main's own,
 * and where it unpacks itself. */
export function helperEnvironment(): NodeJS.ProcessEnv {
  return { ...process.env, ...unpacksTo };
}
