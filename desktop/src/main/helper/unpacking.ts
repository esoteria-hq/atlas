// Where the packaged Windows helper unpacks itself, told to each start of the helper.
import { win32 } from "node:path";

/** A folder in the app's own resources, which an update or uninstall replaces: .NET's default
 * (%TEMP%\.net) kept each build's copy after the app was gone. Per-user installs only. */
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

export function unpackHelperAt(where: Record<string, string>): void {
  unpacksTo = where;
}

export function helperEnvironment(): NodeJS.ProcessEnv {
  return { ...process.env, ...unpacksTo };
}
