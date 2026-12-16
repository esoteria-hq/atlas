// Splits a shell command into visible text, explicit line breaks, tabs, and U+XXXX escape pills
// for hidden, control, bidi, non-ASCII space, filler, variation-selector, or unassigned characters.

export type CommandSegment =
  | { kind: "text"; value: string }
  | { kind: "line-break"; raw: string }
  | { kind: "tab" }
  | { kind: "escape"; label: string; raw: string };

const ESCAPED_CATEGORY = /^[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\p{Zs}\p{Co}\p{Cn}\p{Cs}]$/u;

function isExplicitHidden(cp: number): boolean {
  return (
    (cp >= 0xd800 && cp <= 0xdfff) ||
    cp === 0x034f ||
    (cp >= 0x115f && cp <= 0x1160) ||
    (cp >= 0x17b4 && cp <= 0x17b5) ||
    (cp >= 0x180b && cp <= 0x180f) ||
    cp === 0x2800 ||
    cp === 0x3164 ||
    (cp >= 0xfe00 && cp <= 0xfe0f) ||
    cp === 0xffa0 ||
    (cp >= 0xe0100 && cp <= 0xe01ef)
  );
}

function shouldEscape(ch: string, cp: number): boolean {
  if (ch === " ") return false;
  return isExplicitHidden(cp) || ESCAPED_CATEGORY.test(ch);
}

function formatCodePoint(cp: number): string {
  return `U+${cp.toString(16).toUpperCase().padStart(4, "0")}`;
}

export function segmentCommand(command: string): CommandSegment[] {
  const segments: CommandSegment[] = [];
  let textRun = "";

  const flushText = () => {
    if (textRun) {
      segments.push({ kind: "text", value: textRun });
      textRun = "";
    }
  };

  for (let i = 0; i < command.length;) {
    const ch0 = command[i];
    if (ch0 === "\r" && command[i + 1] === "\n") {
      flushText();
      segments.push({ kind: "line-break", raw: "\r\n" });
      i += 2;
      continue;
    }
    if (ch0 === "\n" || ch0 === "\r") {
      flushText();
      segments.push({ kind: "line-break", raw: ch0 });
      i += 1;
      continue;
    }
    if (ch0 === "\t") {
      flushText();
      segments.push({ kind: "tab" });
      i += 1;
      continue;
    }

    const cp = command.codePointAt(i);
    if (cp === undefined) break;
    const width = cp > 0xffff ? 2 : 1;
    const ch = command.slice(i, i + width);
    if (shouldEscape(ch, cp)) {
      flushText();
      segments.push({ kind: "escape", label: formatCodePoint(cp), raw: ch });
    } else {
      textRun += ch;
    }
    i += width;
  }

  flushText();
  return segments;
}

/** Whether `text` contains any hidden, control, bidi, filler, or non-ASCII space code point. */
export function hasHiddenUnicode(text: string): boolean {
  for (let i = 0; i < text.length;) {
    const ch0 = text[i];
    if (ch0 === "\n" || ch0 === "\r" || ch0 === "\t") {
      i += 1;
      continue;
    }
    const cp = text.codePointAt(i);
    if (cp === undefined) break;
    const width = cp > 0xffff ? 2 : 1;
    const ch = text.slice(i, i + width);
    if (shouldEscape(ch, cp)) return true;
    i += width;
  }
  return false;
}
