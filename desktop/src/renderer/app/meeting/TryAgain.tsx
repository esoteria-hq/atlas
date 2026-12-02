// Try again for what Atlas couldn't do on a meeting (its brief, its write-up, its transcript): busy
// while it goes, the page read again once it went, and a toast saying why not when it didn't. None
// where this Atlas can't try it again.
import { type ReactNode, useState } from "react";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";

export function TryAgain({
  retry,
  failed,
  onChanged,
  className,
  children = "Try again",
}: {
  retry: (() => Promise<unknown>) | null;
  /** What the toast says when it couldn't start again. */
  failed: string;
  onChanged: () => void;
  className?: string;
  children?: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  if (!retry) return null;
  return (
    <Button
      size="sm"
      className={className}
      disabled={busy}
      onClick={() => {
        setBusy(true);
        void retry()
          .then(onChanged, () => toast(failed))
          .finally(() => setBusy(false));
      }}
    >
      {children}
    </Button>
  );
}
