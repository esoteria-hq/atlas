// Per-message React ErrorBoundary: isolates a single message render crash and lets the user copy
// its raw content without losing the rest of the conversation.
import { Component, type ErrorInfo, type ReactNode, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { writeRichClipboard } from "../../lib/rich-copy";
import { useTimer } from "../../lib/timers";

const COPIED_MS = 1200;

interface MessageErrorBoundaryProps {
  rawContent: string;
  children: ReactNode;
}

interface MessageErrorBoundaryState {
  hasError: boolean;
}

function MessageErrorFallback({ rawContent }: { rawContent: string }) {
  const [copied, setCopied] = useState(false);
  const timer = useTimer();

  const handleCopy = () => {
    void writeRichClipboard({ text: rawContent }).then((ok) => {
      if (!ok) return;
      setCopied(true);
      timer.start(COPIED_MS, () => setCopied(false));
    });
  };

  return (
    <div
      role="alert"
      className="flex max-w-[560px] items-center justify-between gap-3 rounded-sheet bg-paper px-[15px] py-[13px] shadow-[inset_0_0_0_1px_var(--color-hair)]"
    >
      <div className="flex min-w-0 items-center gap-2.5">
        <span
          aria-hidden="true"
          className="grid size-7 flex-none place-items-center rounded-[10px] bg-paper-3 text-ink-2"
        >
          <Icon name="alert" size="xs" />
        </span>
        <p className="m-0 text-meta leading-[1.35] font-medium text-ink">
          Couldn&apos;t render this message
        </p>
      </div>
      <Button type="button" variant="quiet" size="sm" onClick={handleCopy}>
        <Icon name={copied ? "check" : "copy"} size="xs" />
        {copied ? "Copied" : "Copy raw"}
      </Button>
    </div>
  );
}

export class MessageErrorBoundary extends Component<
  MessageErrorBoundaryProps,
  MessageErrorBoundaryState
> {
  override state: MessageErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): MessageErrorBoundaryState {
    return { hasError: true };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Message render failed:", error, info.componentStack);
  }

  override render(): ReactNode {
    if (!this.state.hasError) return this.props.children;
    return <MessageErrorFallback rawContent={this.props.rawContent} />;
  }
}
