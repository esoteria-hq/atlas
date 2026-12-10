// The rail's update card, above the account row: a new Atlas being fetched, failed, ready, or just
// installed.
import { useId, useState } from "react";
import type { ReleaseNotes } from "../../../shared/release-notes";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { cn } from "../../lib/utils";
import { useShownArrival, useUpdateStore } from "../../store/update";
import type { UpdateCard as Card } from "./update-foot";
import { RailIcon } from "./RailIcon";
import { UPDATING, useInstallUpdate } from "./use-update";

export function smallerFixes(count: number): string {
  return `Plus ${count} smaller ${count === 1 ? "fix" : "fixes"}.`;
}

export function UpdateCard({ card }: { card: Card }) {
  const store = useUpdateStore();
  const { busy, failure, install, check } = useInstallUpdate();
  const [reading, setReading] = useState(false);
  const title = useId();
  const notes = card.kind === "ready" || card.kind === "arrived" ? card.notes : null;
  const highlight = notes?.new[0] ?? null;
  useShownArrival(card.kind === "arrived" ? card.version : null);
  const heading = {
    getting: { icon: "download", words: `Getting Atlas ${card.version}` },
    failed: { icon: "alert", words: "The update didn't finish" },
    ready: { icon: "upload", words: `Atlas ${card.version} is ready` },
    "engine-waiting": { icon: "clock", words: `Finishing Atlas ${card.version}` },
    "engine-updating": { icon: "reload", words: `Finishing Atlas ${card.version}` },
    arrived: { icon: "check", words: `You're on Atlas ${card.version}` },
  } as const;
  const { icon, words } = heading[card.kind];
  return (
    <section
      aria-labelledby={title}
      data-update-card={card.kind}
      className="mt-2 mb-1 flex flex-col gap-2 rounded-[14px] border border-hair-2 bg-paper-2 p-3 shadow-(--shadow-card)"
    >
      <div className="flex items-center gap-2 text-meta">
        <RailIcon name={icon} size="s" className="flex-none text-ink-2" />
        <b id={title} className="min-w-0 flex-1 truncate font-medium text-ink">
          {words}
        </b>
        {card.kind === "getting" && (
          <span className="flex-none text-faint font-normal text-ink-3 tabular-nums">
            {card.progress}%
          </span>
        )}
        {notes && card.kind === "ready" && (
          <span className="flex-none text-faint">
            <Button variant="link" aria-label="See what's new" onClick={() => setReading(true)}>
              Notes
            </Button>
          </span>
        )}
        {card.kind === "arrived" && (
          <Button
            variant="ghost"
            size="icon-xs"
            aria-label="Close"
            title="Close"
            onClick={store.closeArrival}
          >
            <Icon name="x" size="xs" />
          </Button>
        )}
      </div>
      {card.kind === "getting" && (
        <>
          <UpdateProgressBar progress={card.progress} />
          <p className="m-0 text-faint text-ink-3">Keep working. Atlas asks before it restarts.</p>
        </>
      )}
      {card.kind === "failed" && (
        <>
          <output className="text-faint text-ink-3">{card.error}</output>
          <Button size="sm" variant="quiet" className="self-start" onClick={() => void check()}>
            Retry
          </Button>
        </>
      )}
      {card.kind === "engine-waiting" && (
        <p className="m-0 text-faint text-ink-3">Waiting until your current work finishes.</p>
      )}
      {card.kind === "engine-updating" && (
        <>
          <UpdateProgressBar />
          <p className="m-0 text-faint text-ink-3">
            {card.step === "service" ? "Restarting engine…" : "Preparing update…"}
          </p>
        </>
      )}
      {highlight && (
        <p className="m-0 line-clamp-2 text-faint leading-[1.45] text-ink-3">
          <b className="font-medium text-ink-2">{highlight.name}.</b> {highlight.sentence}
        </p>
      )}
      {notes && card.kind !== "ready" && (
        <p className="m-0 text-faint">
          <Button variant="link" onClick={() => setReading(true)}>
            See what's new
          </Button>
        </p>
      )}
      {card.kind === "ready" && (
        <>
          {failure && <output className="text-faint text-ink">{failure}</output>}
          <div className="flex gap-1.5 pt-0.5">
            <Button
              size="sm"
              variant="primary"
              className="flex-1"
              aria-label={busy || card.installing ? UPDATING : "Restart to update"}
              disabled={busy || card.installing}
              onClick={() => void install()}
            >
              {busy || card.installing ? UPDATING : "Restart"}
            </Button>
            <Button
              size="sm"
              variant="quiet"
              disabled={busy || card.installing}
              onClick={() => store.later(card.version)}
            >
              Later
            </Button>
          </div>
        </>
      )}
      {notes && reading && (
        <WhatsNew version={card.version} notes={notes} onClose={() => setReading(false)} />
      )}
    </section>
  );
}

function UpdateProgressBar({ progress }: { progress?: number }) {
  const determinate = progress !== undefined;
  return (
    <div
      role="progressbar"
      aria-label="Update"
      aria-valuemin={determinate ? 0 : undefined}
      aria-valuemax={determinate ? 100 : undefined}
      aria-valuenow={progress}
      className="relative h-1 overflow-hidden rounded-full bg-paper-3"
    >
      <i
        className={cn(
          "block h-full rounded-full bg-work",
          determinate
            ? "transition-[width] duration-300 motion-reduce:transition-none"
            : "absolute inset-y-0 left-0 w-[35%] motion-safe:animate-progress-slide motion-reduce:left-[20%]",
        )}
        style={determinate ? { width: `${progress}%` } : undefined}
      />
    </div>
  );
}

function WhatsNew({
  version,
  notes,
  onClose,
}: {
  version: string;
  notes: ReleaseNotes;
  onClose: () => void;
}) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent className="inset-x-0 top-[15vh] mx-auto flex max-h-[70vh] w-[min(480px,calc(100vw-32px))] flex-col gap-4 overflow-y-auto rounded-[16px] border border-hair-2 bg-paper-2 p-5 shadow-pop">
        <DialogTitle className="m-0 font-display text-title">
          What's new in Atlas {version}
        </DialogTitle>
        <WhatsNewList notes={notes} />
        <div className="flex justify-end border-t border-hair-2 pt-3">
          <Button size="sm" variant="quiet" onClick={onClose}>
            Close
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function WhatsNewList({ notes, className }: { notes: ReleaseNotes; className?: string }) {
  const part = "m-0 flex list-none flex-col gap-2 p-0 text-meta text-ink-2";
  const label = "m-0 text-faint font-medium text-ink-3";
  return (
    <div className={cn("flex flex-col gap-4", className)}>
      {notes.new.length > 0 && (
        <section aria-label="New" className="flex flex-col gap-2">
          <h3 className={label}>New</h3>
          <ul className={part}>
            {notes.new.map((line) => (
              <li key={line.name}>
                <b className="font-bold text-ink">{line.name}.</b> {line.sentence}
              </li>
            ))}
          </ul>
        </section>
      )}
      {notes.fixed.length > 0 && (
        <section aria-label="Fixed" className="flex flex-col gap-2">
          <h3 className={label}>Fixed</h3>
          <ul className={part}>
            {notes.fixed.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      )}
      {notes.moreFixes > 0 && (
        <p className="m-0 text-meta text-ink-3">{smallerFixes(notes.moreFixes)}</p>
      )}
    </div>
  );
}
