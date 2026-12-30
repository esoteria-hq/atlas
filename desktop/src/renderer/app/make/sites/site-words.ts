// Every word the sites shelf, its tile and the site view print, each once
// (`make-site-words.test.ts`).

export const SITE_WORDS = {
  shelf: "Sites and apps",
  now: "Now",
  underWay: "Under way",
  changes: "Changes",
  sayWhatToChange: "Say what to change",
  ready: "Ready for your yes",
  accepted: "Accepted",
  setAside: "Set aside",
  onIt: "Atlas is on it.",
  done: "Done",
  couldNot: "Atlas couldn't finish this.",
  stopped: "Stopped",
  files: (n: number) => (n === 1 ? "1 file changed" : `${n} files changed`),
} as const;
