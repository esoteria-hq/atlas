// Glances on this Mac or PC, wired to main: the watcher over the helper, the outbox in
// $ATLAS_HOME/glance-outbox sent over Compose's connection, and the tally in the desktop's log.
import { randomUUID } from "node:crypto";
import { rm } from "node:fs/promises";
import { join } from "node:path";
import { atlasHome } from "../atlas-home";
import { readConnection } from "../connection";
import { readThisDevice } from "../device/this-device";
import type { Helper } from "../helper";
import { type AccountsLine, followConnectedAccounts } from "./app-accounts";
import { type GlanceLine, GlanceOutbox } from "./outbox";
import { GlanceTally } from "./tally";
import { GlanceWatcher, type MoveEvent } from "./watcher";
import { macEdge } from "../../preload/edges/mac";
import { answer } from "../answer";
import { signInOf } from "../whose-sign-in";

export type { MoveEvent };

export interface Glances {
  switched(on: boolean): void;
  moved(event: MoveEvent): void;
  stop(): void;
}

const outboxFolder = () => join(atlasHome(), "glance-outbox");
let running: GlanceOutbox | null = null;

export function startGlances({
  helper,
  line,
  pressing,
}: {
  helper: Pick<Helper, "request" | "grants">;
  line: GlanceLine & AccountsLine;
  pressing: () => boolean;
}): Glances {
  const device = readThisDevice();
  let on = device.connectors.includes("mac_glances");
  const tally = new GlanceTally((text) => console.warn(`[glances] ${text}`));
  const outbox = new GlanceOutbox({
    directory: outboxFolder(),
    line,
    deviceId: () => device.deviceId,
    switchedOn: () => on,
    signedIn: () => {
      const connection = readConnection();
      return connection?.token ? signInOf(connection) : null;
    },
    tally,
  });
  running = outbox;
  const accounts = followConnectedAccounts(line);
  const watcher = new GlanceWatcher({
    helper,
    accessibility: async () => (await helper.grants())?.accessibility === true,
    outbox,
    tally,
    ownPid: process.pid,
    now: Date.now,
    newId: randomUUID,
    platform: process.platform,
    pressing,
    accounts: accounts.current,
  });
  outbox.start();
  watcher.switched(on);
  return {
    switched: (now) => {
      on = now;
      watcher.switched(now);
      if (now) void outbox.send();
    },
    moved: (event) => watcher.moved(event),
    stop: () => {
      watcher.switched(false);
      outbox.stop();
      accounts.stop();
    },
  };
}

/** Forget everything, before the engine forgets: stops sending and deletes every Glance waiting on
 * this computer, keeping none until `releaseGlanceOutbox` (GlanceOutbox.hold). */
export async function holdGlanceOutbox(): Promise<void> {
  if (running) await running.hold();
  else await rm(outboxFolder(), { recursive: true, force: true });
}

/** Once the engine has forgotten, or failed to: Glances are kept and sent again. */
export function releaseGlanceOutbox(): void {
  running?.release();
}

/** Sign out: deletes every Glance waiting on this computer, so whoever signs in next sends none of
 * them; a send under way finishes first. */
export async function forgetGlanceOutbox(): Promise<void> {
  await holdGlanceOutbox();
  releaseGlanceOutbox();
}

/** window.atlas.mac's Forget everything: held and emptied before the engine forgets, let go once it
 * is done (or failed), so nothing waiting here from before reaches it after. */
export function answerGlanceHolds(): void {
  answer(macEdge, {
    holdGlances: () => holdGlanceOutbox(),
    releaseGlances: () => releaseGlanceOutbox(),
  });
}
