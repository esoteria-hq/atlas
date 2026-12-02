// Processes a command started, as a test looks for them: whether one is still running, and
// commands whose children slip out of their parent's process group.

/** A child that starts a session of its own (out of its parent's process group), says its id and
 * keeps the output open, while its parent waits. */
export const LEAVES_ITS_SESSION = `perl -MPOSIX -e '$|=1; my $p = fork; if ($p == 0) { POSIX::setsid(); sleep 30; exit } print "$p\\n"; sleep 30'`;

/** A child that starts a session of its own, lets go of the output and keeps working, while its
 * parent says its id and exits at once: neither a group nor a parent ties it to the run. */
export const SLIPS_AWAY_AND_WORKS = `perl -MPOSIX -e '$|=1; my $p = fork; if ($p == 0) { POSIX::setsid(); close STDOUT; close STDERR; 1 while 1; exit } print "$p\\n"'`;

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
