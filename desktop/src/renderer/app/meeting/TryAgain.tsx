// Try again for what Atlas couldn't do on a meeting: its brief, its write-up or its transcript.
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
