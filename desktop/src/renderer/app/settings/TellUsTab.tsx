// Settings' Tell us: where the user writes Esoteria a few words (`feedback.send`).
import { useRef, useState } from "react";
import { MOST_WORDS } from "../../api/feedback";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { usePressHeld } from "../../store/reach";
import { SettingsFrame } from "./SettingsPage";
import { CARD } from "./settings-parts";

type Note = "writing" | "sending" | "failed";

export const THANKS = "Thanks, we read every note.";

export function TellUsTab() {
  const sources = useSources();
  const [words, setWords] = useState("");
  const [note, setNote] = useState<Note>("writing");
  const sending = note === "sending";
  const waits = usePressHeld();
  const canCancel = !sending || waits;
  const sendings = useRef<AbortController | null>(null);
  const send = async () => {
    const going = new AbortController();
    sendings.current = going;
    setNote("sending");
    const sent = await attempt(sources.tellUs(words.trim(), going.signal));
    if (!sent.ok) {
      if (!going.signal.aborted) setNote("failed");
      return;
    }
    setWords("");
    setNote("writing");
    toast(THANKS);
  };
  const cancel = () => {
    sendings.current?.abort();
    setNote("writing");
  };
  return (
    <SettingsFrame tab="tellUs">
      <div className={cn(CARD, "flex flex-col gap-3 p-5")}>
        <p className="m-0 text-meta text-ink-2">Tell us what you think. A few words is plenty.</p>
        <Textarea
          aria-label="Your note"
          size="lines"
          maxLength={MOST_WORDS}
          readOnly={sending}
          value={words}
          onChange={(event) => {
            setWords(event.target.value);
          }}
        />
        {note === "failed" && (
          <p role="status" className="m-0 text-meta text-ink-2">
            Couldn't send your note. Your words are still here.
          </p>
        )}
        <div className="flex justify-end gap-2">
          {sending && (
            <Button size="sm" disabled={!canCancel} onClick={cancel}>
              Cancel
            </Button>
          )}
          <Button
            keepWidth
            size="sm"
            variant="primary"
            disabled={sending || !words.trim()}
            onClick={() => void send()}
          >
            {sending ? "Sending…" : note === "failed" ? "Try again" : "Send"}
          </Button>
        </div>
      </div>
    </SettingsFrame>
  );
}
