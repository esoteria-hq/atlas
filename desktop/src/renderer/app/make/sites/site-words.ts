// Every word the sites shelf, its tile and the site view print (FIX-SPEC-CODING-1 C1-R7), each once,
// from the concept's table and nowhere else. `make-site-words.test.ts` holds this folder to it.
import { lasted } from "../../session";

export const SITE_WORDS = {
  shelf: "Sites and apps",
  changes: "Changes",
  sayWhatToChange: "Say what to change",
  ready: "Ready for your yes",
  accepted: "Accepted",
  setAside: "Set aside",
  onIt: "Atlas is on it.",
  done: "Done",
  couldNot: "Atlas couldn't finish this.",
  stopped: "Stopped",
  all: (n: number) => `All ${n}`,
  fewer: "Fewer",
  files: (n: number) => (n === 1 ? "1 file changed" : `${n} files changed`),
  /** How long a job under way has worked (C1-R6, Fable's ruling 2): the app's own length of time
   * (`lasted`, the chat's step line's), and nothing under a minute. */
  worked: (ms: number) => (ms < 60_000 ? null : lasted(ms / 1000)),
} as const;
