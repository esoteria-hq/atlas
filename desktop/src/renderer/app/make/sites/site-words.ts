// Every word the sites shelf, its tile and the site view print, each once
// (`make-site-words.test.ts`).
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
  worked: (ms: number) => (ms < 60_000 ? null : lasted(ms / 1000)),
} as const;
