// A page that throws must not blank the whole window (old Atlas
// apps/desktop/src/renderer/components/CrashBoundary.tsx): the page's place shows a calm card
// with the one move that fixes it, and the crash stays in the console.
import { Component, type ErrorInfo, type ReactNode } from "react";
import { Button } from "./ui/button";

export class CrashBoundary extends Component<
  { children: ReactNode; label: string },
  { crashed: boolean }
> {
  state = { crashed: false };

  static getDerivedStateFromError(): { crashed: boolean } {
    return { crashed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error(`[atlas] ${this.props.label} crashed:`, error, info.componentStack);
  }

  render(): ReactNode {
    return this.state.crashed ? <CrashCard /> : this.props.children;
  }
}

function CrashCard() {
  return (
    <div className="mx-auto max-w-[760px] px-7 pt-7">
      <div className="flex flex-col items-center gap-2 rounded-paper-2 bg-paper-2 px-6 py-10 text-center shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
        <b className="text-title">Atlas hit a snag</b>
        <span className="max-w-[46ch] text-meta text-ink-2">
          Something in this window stopped responding. Your data is safe. A reload usually clears
          it.
        </span>
        <Button variant="primary" className="mt-2" onClick={() => window.location.reload()}>
          Reload
        </Button>
      </div>
    </div>
  );
}
