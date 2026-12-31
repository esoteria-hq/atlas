// Forget on What Atlas knows: a line's words taken out of everywhere Atlas keeps them
// (docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md).
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { MEMORY_KEY, type PointKind, type ShownLine, useMemoryMarkers } from "../../api/memory";
import { useMemoryApi } from "../../api/engine-memory";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { WalkGroup } from "../../components/walk";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useOffline } from "../../store/reach";
import { LINE, LINES, OFF, SectionHead, TextKey, THIRD } from "./memory-parts";

/** The overview's kinds whose lines live in USER.md or MEMORY.md, which Forget reaches. */
export const FORGETTABLE: ReadonlySet<PointKind> = new Set<PointKind>([
  "about",
  "context",
  "preference",
  "business",
  "selling",
]);

const ASKS =
  "Forget this everywhere, history and People included? There's no Undo. Atlas keeps only a short marker of the topic so it isn't learned again.";

const STORE_LABEL: Record<string, string> = {
  Rolodex: "People",
  "Rolodex notes": "People notes",
};

export function ForgetLine({
  line: { text, shown },
  disabled,
  inWords = false,
}: {
  line: ShownLine;
  disabled?: boolean;
  /** Its key is a word among a line's others, not a button of its own. */
  inWords?: boolean;
}) {
  const memoryApi = useMemoryApi();
  const queries = useQueryClient();
  const offline = useOffline();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  const forget = async () => {
    if (offline) {
      toast(OFF);
      return;
    }
    setBusy(true);
    const forgot = await attempt(memoryApi.forgetEverywhere(text));
    if (forgot.ok) {
      const { marker, stillIn } = forgot.value;
      toast(
        stillIn.length === 0
          ? `Forgotten everywhere. Atlas keeps only “${marker.topic}” under Don't relearn, so it isn't learned again.`
          : `Atlas couldn't forget it from ${stillIn.map((store) => STORE_LABEL[store] ?? store).join(", ")} just now. Press Forget again in a moment.`,
      );
      setAsking(false);
    } else toast("Atlas couldn't forget that just now. Try again in a moment.");
    await queries.invalidateQueries({ queryKey: MEMORY_KEY });
    setBusy(false);
  };

  if (!asking && inWords)
    return (
      <TextKey
        label={`Forget: ${shown}`}
        disabled={disabled || offline}
        onClick={() => setAsking(true)}
      >
        Forget
      </TextKey>
    );
  if (!asking)
    return (
      <Button
        variant="ghost"
        size="sm"
        aria-label={`Forget: ${shown}`}
        title={offline ? OFF : "Forget everywhere"}
        disabled={disabled || offline}
        onClick={() => setAsking(true)}
      >
        Forget
      </Button>
    );
  return (
    <div role="group" aria-label={`Forget: ${shown}`} className="flex flex-col gap-1">
      <span className="max-w-[40ch] text-meta text-ink-2">{ASKS}</span>
      <div className="flex gap-1">
        <Button size="sm" disabled={busy} onClick={() => void forget()}>
          Forget everywhere
        </Button>
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => setAsking(false)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}

/** What the user had Atlas forget, a few words each; `onLane`, as a leaf beside Memory's others. */
export function DontRelearn({ onLane = false }: { onLane?: boolean }) {
  const memoryApi = useMemoryApi();
  const queries = useQueryClient();
  const offline = useOffline();
  const read = useMemoryMarkers();
  const [busy, setBusy] = useState<number | null>(null);
  const markers = read.data ?? [];
  if (markers.length === 0) return null;

  const remove = async (id: number, topic: string) => {
    setBusy(id);
    const removed = await attempt(memoryApi.removeMarker(id));
    if (removed.ok) toast(`Removed. Atlas may learn about “${topic}” again.`);
    else toast("Atlas couldn't remove that just now. Try again in a moment.");
    await queries.invalidateQueries({ queryKey: MEMORY_KEY });
    setBusy(null);
  };

  const words = (
    <p className="m-0 max-w-[62ch] text-body text-ink-3">
      What you had Atlas forget. It keeps only these few words, so it doesn't learn the same thing
      again. Remove one and Atlas may learn it again.
    </p>
  );
  const list = (
    <ul className={LINES}>
      {markers.map((marker) => (
        <li key={marker.id} className={LINE}>
          <span className="col-start-1">{marker.topic}</span>
          <Button
            variant="ghost"
            size="sm"
            aria-label={`Remove marker: ${marker.topic}`}
            title={offline ? OFF : undefined}
            disabled={offline || busy === marker.id}
            onClick={() => void remove(marker.id, marker.topic)}
            className={cn(THIRD)}
          >
            Remove
          </Button>
        </li>
      ))}
    </ul>
  );
  if (onLane)
    return (
      <WalkGroup name="Don't relearn">
        <div data-walk-item="" className="leaf memory-leaf w-[308px]">
          {words}
          <div className="min-h-0 overflow-y-auto px-2">{list}</div>
        </div>
      </WalkGroup>
    );
  return (
    <section aria-label="Don't relearn" className="flex flex-col gap-2">
      <SectionHead title="Don't relearn" />
      {words}
      {list}
    </section>
  );
}
