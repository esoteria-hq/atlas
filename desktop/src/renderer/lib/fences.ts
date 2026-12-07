// Markdown code fences as CommonMark reads them: a fence closes only on a run of its own character
// at least as long.

const RUN = /^ {0,3}(`{3,}|~{3,})(.*)$/;

export interface Fence {
  char: "`" | "~";
  length: number;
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
