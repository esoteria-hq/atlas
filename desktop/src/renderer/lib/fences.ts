// Markdown code fences as CommonMark reads them: a run of three or more backticks or tildes, at
// most three spaces in; a fence closes only on a run of its own character at least as long, with
// nothing after it. Shared by the MEDIA: line reader and the streaming repair step.

const RUN = /^ {0,3}(`{3,}|~{3,})(.*)$/;

/** The fence open: its character and the length of its run. */
export interface Fence {
  char: "`" | "~";
  length: number;
  /** The run as written, which closes it. */
  run: string;
}

/** The fence open after `line`, and whether `line` opened or closed one. */
export function fenceAfter(open: Fence | null, line: string): [Fence | null, boolean] {
  const found = RUN.exec(line);
  if (!found) return [open, false];
  const [, run = "", rest = ""] = found;
  const char = run.startsWith("`") ? "`" : "~";
  if (!open) {
    // A backtick fence's info string can't hold a backtick; such a line isn't a fence.
    if (char === "`" && rest.includes("`")) return [null, false];
    return [{ char, length: run.length, run }, true];
  }
  if (char === open.char && run.length >= open.length && !rest.trim()) return [null, true];
  return [open, false];
}
