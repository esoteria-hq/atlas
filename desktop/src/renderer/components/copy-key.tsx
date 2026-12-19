// Copy: puts words on the clipboard and says "Copied" for a moment.
import { type RefObject, useEffect, useRef, useState } from "react";
import {
  type RichClipboardContent,
  markdownToClipboardHtml,
  selectedRichContent,
  writeRichClipboard,
} from "../lib/rich-copy";
import { after } from "../lib/timers";
import { Icon } from "./icon";
import { Button } from "./ui/button";

const COPIED_MS = 1200;

export function CopyKey({
  text,
  rich = false,
  containerRef,
}: {
  text: string;
  rich?: boolean | undefined;
  containerRef?: RefObject<HTMLElement | null> | undefined;
}) {
  const [copied, setCopied] = useState(false);
  // Clicking the button collapses the active selection on mousedown before click fires.
  const pendingSelection = useRef<RichClipboardContent | null>(null);
  useEffect(() => {
    if (!copied) return;
    return after(COPIED_MS, () => setCopied(false));
  }, [copied]);
  const label = copied ? "Copied" : "Copy";
  const captureSelection = () => {
    pendingSelection.current = rich ? selectedRichContent(containerRef?.current ?? null) : null;
  };
  const clearSelection = () => {
    pendingSelection.current = null;
  };
  const copy = () => {
    const captured = pendingSelection.current;
    pendingSelection.current = null;
    const payload = rich
      ? (captured ??
        selectedRichContent(containerRef?.current ?? null) ?? {
          text,
          html: markdownToClipboardHtml(text),
        })
      : { text };
    void writeRichClipboard(payload).then((ok) => {
      if (ok) setCopied(true);
    });
  };
  return (
    <Button
      variant="faint"
      size="icon-sm"
      aria-label={label}
      title={label}
      onMouseDown={captureSelection}
      onBlur={clearSelection}
      onKeyDown={clearSelection}
      onClick={copy}
    >
      <Icon name={copied ? "check" : "copy"} size="xs" />
    </Button>
  );
}
