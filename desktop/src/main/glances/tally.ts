// What became of the Glances since the last report, said as one line in the desktop's log
// (`main/log-file.ts`): how many were sent, dropped as near-copies, dropped as never read, dropped
// as an app's site for an account the user didn't connect, and how many wait on this computer while
// the engine is out of reach. Counts only, never what was read.

export class GlanceTally {
  sent = 0;
  nearCopies = 0;
  neverRead = 0;
  notConnected = 0;
  /** How many the outbox held the last time it couldn't reach the engine; 0 once it sent them. */
  heldOffline = 0;

  constructor(private readonly log: (line: string) => void) {}

  /** Logs the line when anything happened or waits, then starts counting again. */
  report(): void {
    if (this.sent + this.nearCopies + this.neverRead + this.notConnected + this.heldOffline === 0)
      return;
    this.log(
      `${this.sent} sent, ${this.nearCopies} dropped as near-copies, ` +
        `${this.neverRead} dropped as never read, ` +
        `${this.notConnected} dropped as an account not connected, ` +
        `${this.heldOffline} held while offline`,
    );
    this.sent = 0;
    this.nearCopies = 0;
    this.neverRead = 0;
    this.notConnected = 0;
  }
}
