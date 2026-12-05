// Apps that also open on ⌥Space out of the box, so one press would start them and Talk to Atlas
// both (live 2026-10-20: ChatGPT's Mini opened over Atlas's answer, live-test-fixes 24). They
// listen in ways macOS doesn't report, so Atlas names the ones it knows when they are running.
import { execFile } from "node:child_process";

/** Each app by the end of its running executable's path, and its name as the rep knows it. */
const ON_OPTION_SPACE: [RegExp, string][] = [
  [/\/ChatGPT\.app\/Contents\/MacOS\/ChatGPT$/, "ChatGPT"],
  [/\/Raycast\.app\/Contents\/MacOS\/Raycast$/, "Raycast"],
  [/\/Alfred( \d+)?\.app\/Contents\/MacOS\/Alfred$/, "Alfred"],
];

/** The first known app running in `processes` (one executable path a line) that also opens on
 * `accelerator`; null for any other key, or none running. */
export function alsoOnKey(accelerator: string, processes: string): string | null {
  if (accelerator !== "Alt+Space") return null;
  const running = processes.split("\n").map((line) => line.trim());
  for (const [path, name] of ON_OPTION_SPACE)
    if (running.some((each) => path.test(each))) return name;
  return null;
}

/** The running processes' executable paths, one a line ("" when ps can't say). */
export function runningProcesses(): Promise<string> {
  return new Promise((resolve) =>
    execFile(
      "/bin/ps",
      ["-axo", "comm="],
      { timeout: 3000, maxBuffer: 1024 * 1024, windowsHide: true },
      (error, out) => resolve(error ? "" : out),
    ),
  );
}
