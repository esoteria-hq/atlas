// Renders a command in an LTR-isolated monospace block with visible pills for tabs, line breaks,
// and hidden or bidi Unicode characters so approval cards cannot be visually spoofed.
import { Fragment, type ReactNode } from "react";
import { type CommandSegment, segmentCommand } from "../../../shared/command-segments";

const WHITESPACE_PILL =
  "mx-0.5 inline-block rounded-[4px] bg-paper-3 px-1 font-mono text-label text-ink-3 select-none";
const ESCAPE_PILL =
  "mx-0.5 inline-block rounded-[4px] bg-paused-soft px-1 font-mono text-label font-medium text-paused";

function segmentWidth(segment: CommandSegment): number {
  if (segment.kind === "text") return segment.value.length;
  if (segment.kind === "tab") return 1;
  return segment.raw.length;
}

function renderSegments(command: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let offset = 0;
  for (const segment of segmentCommand(command)) {
    const key = `${offset}:${segment.kind}`;
    offset += segmentWidth(segment);
    if (segment.kind === "text") {
      nodes.push(<Fragment key={key}>{segment.value}</Fragment>);
    } else if (segment.kind === "tab") {
      nodes.push(
        <span key={key} className={WHITESPACE_PILL}>
          ⇥
        </span>,
      );
    } else if (segment.kind === "line-break") {
      nodes.push(
        <Fragment key={key}>
          <span className={WHITESPACE_PILL}>↵</span>
          {"\n"}
        </Fragment>,
      );
    } else {
      nodes.push(
        <span key={key} data-local-tool-escape="true" className={ESCAPE_PILL}>
          {segment.label}
        </span>,
      );
    }
  }
  return nodes;
}

export function CommandBlock({ command, className = "" }: { command: string; className?: string }) {
  return (
    <pre
      aria-label="Command"
      dir="ltr"
      className={`m-0 overflow-x-auto rounded-inset bg-paper p-2.5 font-mono text-faint whitespace-pre-wrap break-all text-ink-2 [unicode-bidi:isolate] ${className}`.trim()}
    >
      {renderSegments(command)}
    </pre>
  );
}

/** Inline LTR-isolated text that surfaces hidden or bidi Unicode characters as U+XXXX pills. */
export function InlineUnicodeText({ text }: { text: string }) {
  return (
    <span dir="ltr" className="[unicode-bidi:isolate]">
      {renderSegments(text)}
    </span>
  );
}
