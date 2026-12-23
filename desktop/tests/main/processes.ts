// Processes a command started, as a test looks for them.
import { vi } from "vitest";

/**
 * A child that starts a session of its own, says its id and keeps the output open, while its parent
 * waits.
 */
export const LEAVES_ITS_SESSION = `perl -MPOSIX -e '$|=1; my $p = fork; if ($p == 0) { POSIX::setsid(); sleep 30; exit } print "$p\\n"; sleep 30'`;

/**
 * A child that starts a session of its own and lets go of the output while its parent says its id
 * and exits.
 */
export const SLIPS_AWAY_AND_WORKS = `perl -MPOSIX -e '$|=1; my $p = fork; if ($p == 0) { POSIX::setsid(); close STDOUT; close STDERR; 1 while 1; exit } print "$p\\n"'`;

/** A command whose first program outlives the shell that started it, in the command's own process
 * group with no parent there, and says its id in `file` while the command goes on. */
export const leavesAProgram = (file: string) =>
  `(sleep 60 & echo $! > '${file}.tmp'; mv '${file}.tmp' '${file}'); exec sleep 60`;

/** The same in a process group of its own, as job control and node's `detached` make. */
export const leavesAProgramApart = (file: string) =>
  `perl -e 'setpgrp(0, 0); exec @ARGV' /bin/sh -c "${leavesAProgram(file)}"; true`.replaceAll(
    "$!",
    "\\$!",
  );

/** The next signal to a process group reaches its leader alone, as when macOS misses a program
 * being started just then; every later one reaches the whole group. */
export function missTheGroupOnce(): void {
  const kill = process.kill.bind(process);
  let missed = false;
  vi.spyOn(process, "kill").mockImplementation((target, signal) => {
    if (missed || target >= 0) return kill(target, signal);
    missed = true;
    return kill(-target, signal);
  });
}

/** Whether `pid` still runs `withinMs` on: a process just stopped takes a moment to be gone. */
export async function stillRunning(pid: number, withinMs = 1000): Promise<boolean> {
  for (let tries = 0; tries < withinMs / 50; tries += 1) {
    try {
      process.kill(pid, 0);
    } catch {
      return false;
    }
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
  return true;
}
