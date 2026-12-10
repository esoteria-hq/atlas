// Windows Hidden metadata is cached only for one on-demand ask, one query per visited folder.
import { execFile } from "node:child_process";
import { basename, dirname } from "node:path";
import { promisify } from "node:util";
import { DeviceRefused } from "../device/asks";
import { isRecord, isStringList } from "../../shared/narrow";

const run = promisify(execFile);
interface FolderAttributes {
  hidden: boolean;
  children: string[];
}

export function hiddenForAsk() {
  let root: string | undefined;
  const folders = new Map<string, Promise<FolderAttributes>>();
  return async (paths: readonly string[]): Promise<boolean> => {
    if (process.platform !== "win32") return false;
    const query = (folder: string) => {
      let result = folders.get(folder);
      if (!result) {
        result = folderAttributes(folder);
        folders.set(folder, result);
      }
      return result;
    };
    root ??= paths[0];
    if (!root) return false;
    if ((await query(root)).hidden) return true;
    for (const path of paths) {
      if (path === root) continue;
      const folder = dirname(path);
      const attributes = await query(folder);
      if (
        attributes.hidden ||
        attributes.children.some((name) => name.toLowerCase() === basename(path).toLowerCase())
      )
        return true;
    }
    return false;
  };
}

export const hiddenAttributes = async (paths: readonly string[]) => hiddenForAsk()(paths);

async function folderAttributes(folder: string): Promise<FolderAttributes> {
  const payload = Buffer.from(folder, "utf8").toString("base64");
  const script = String.raw`$ErrorActionPreference = 'Stop';
[Console]::OutputEncoding = [Text.UTF8Encoding]::new();
$path = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('${payload}'));
if (-not [IO.Directory]::Exists($path)) {
  [Console]::WriteLine('{"hidden":false,"children":[]}'); exit 0
}
$hidden = (([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::Hidden) -ne 0);
$sb = [Text.StringBuilder]::new();
[void]$sb.Append('{"hidden":');
if ($hidden) { [void]$sb.Append('true') } else { [void]$sb.Append('false') }
[void]$sb.Append(',"children":[');
if (-not $hidden) {
  $first = $true;
  foreach ($entry in [IO.DirectoryInfo]::new($path).EnumerateFileSystemInfos()) {
    if (($entry.Attributes -band [IO.FileAttributes]::Hidden) -ne 0) {
      if (-not $first) { [void]$sb.Append(',') }
      $first = $false;
      [void]$sb.Append('"');
      foreach ($ch in $entry.Name.ToCharArray()) {
        $code = [int]$ch;
        if ($code -eq 92) { [void]$sb.Append('\\') }
        elseif ($code -eq 34) { [void]$sb.Append('\"') }
        elseif ($code -lt 32) { [void]$sb.Append('\u' + $code.ToString('x4')) }
        else { [void]$sb.Append($ch) }
      }
      [void]$sb.Append('"');
    }
  }
}
[void]$sb.Append(']}');
[Console]::WriteLine($sb.ToString())`;
  try {
    // Cold PowerShell 5.1 on a loaded 4-core Windows runner can exceed 15 s before running the
    // script; avoiding utility cmdlets skips module autoloading and 45 s absorbs runner cold starts.
    const { stdout } = await run(
      "powershell.exe",
      [
        "-NoProfile",
        "-NonInteractive",
        "-EncodedCommand",
        Buffer.from(script, "utf16le").toString("base64"),
      ],
      { windowsHide: true, timeout: 45_000, maxBuffer: 1024 * 1024 },
    );
    const result: unknown = JSON.parse(stdout.trim());
    if (!isRecord(result) || typeof result.hidden !== "boolean" || !isStringList(result.children))
      throw new Error("bad metadata");
    return { hidden: result.hidden, children: result.children };
  } catch {
    throw new DeviceRefused("no_permission", "Atlas couldn't check the note's folder attributes.");
  }
}
