// Tell us: the rail's small box where the user writes Esoteria a few words (`feedback.send`).
// Return makes a new line and only Send sends, so the box needs no fresh-press guard. A note that
// couldn't go keeps its words and offers Try again; one that went closes the box and thanks them.
// A note waiting for Atlas's connection can still be cancelled, and then never goes.
import { useRef, useState } from "react";
import { MOST_WORDS } from "../../api/feedback";
import { useSources } from "../../api/sources";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { usePressHeld } from "../../store/reach";

/** Where the note is: being written, on its way, or back after it couldn't go. */
type Note = "writing" | "sending" | "failed";

export const THANKS = "Thanks, we read every note.";

export function TellUsDialog({ onClose }: { onClose: () => void }) {
  const sources = useSources();
  const [words, setWords] = useState("");
  const [note, setNote] = useState<Note>("writing");
  const sending = note === "sending";
  // Sent while Atlas connects, the note waits for it, and Cancel still stops it.
  const waits = usePressHeld();
  const closes = !sending || waits;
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
    onClose();
    toast(THANKS);
  };
  const cancel = () => {
    sendings.current?.abort();
    onClose();
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && closes) cancel();
      }}
    >
      <DialogContent className="inset-x-0 top-[20vh] mx-auto flex w-[min(440px,calc(100vw-32px))] flex-col gap-3 rounded-paper-2 bg-paper p-5 shadow-pop">
        <DialogTitle className="m-0 font-display text-title">Tell us</DialogTitle>
        <p className="m-0 text-meta text-ink-2">Tell us what you think. A few words is plenty.</p>
        <Textarea
          aria-label="Your note"
          size="lines"
          autoFocus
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
          <Button size="sm" disabled={!closes} onClick={cancel}>
            Cancel
          </Button>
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
      </DialogContent>
    </Dialog>
  );
}
