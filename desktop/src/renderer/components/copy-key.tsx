// Copy: puts words (an answer of Atlas's, or a message of the rep's) on the clipboard, and says
// "Copied" for a moment.
import { useEffect, useState } from "react";
import { Icon } from "./icon";
import { Button } from "./ui/button";
import { after } from "../lib/timers";

/** How long Copy says "Copied". */
const COPIED_MS = 1200;

export function CopyKey({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    return after(COPIED_MS, () => setCopied(false));
  }, [copied]);
  const label = copied ? "Copied" : "Copy";
  return (
    <Button
      variant="faint"
      size="icon-sm"
      aria-label={label}
      title={label}
      onClick={() => void navigator.clipboard.writeText(text).then(() => setCopied(true))}
    >
      <Icon name={copied ? "check" : "copy"} size="xs" />
    </Button>
  );
}
