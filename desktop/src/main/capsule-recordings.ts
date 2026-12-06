// Show the capsule in recordings: a Settings switch, off by default, told to the capsule window.
import { answer } from "./answer";
import { readCapsuleInRecordings, writeCapsuleInRecordings } from "./desktop-state";
import { capsuleRecordingsEdge } from "../preload/edges/capsule-recordings";

interface Recordings {
  read(): Promise<boolean>;
  /** Switches it, and answers whether it is on now: unchanged when it can't be saved. */
  set(on: boolean): boolean;
}

/** The switch over this computer's settings at `path`; the capsule hears it once the file can be
 * read, and on each change. */
export function capsuleRecordings({
  capsule,
  path,
}: {
  capsule: { setInRecordings(on: boolean): void };
  path?: string;
}): Recordings {
  const read = () => readCapsuleInRecordings(path);
  void read().then((on) => capsule.setInRecordings(on));
  return {
    read,
    set: (on) => {
      try {
        writeCapsuleInRecordings(on, path);
      } catch {
        // The switch as it was: a read now can fail as the save did (another program holding the
        // file) and answer the default.
        return !on;
      }
      capsule.setInRecordings(on);
      return on;
    },
  };
}

export function answerCapsuleRecordings(recordings: Recordings): void {
  answer(capsuleRecordingsEdge, {
    read: () => recordings.read(),
    set: (_event, on: unknown) => recordings.set(on === true),
  });
}
