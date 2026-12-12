// Send Feedback modal and shared Tell us form with opt-in desktop/engine logs and device
// diagnostics.
import { useId, useRef, useState } from "react";
import { MOST_WORDS, useFeedbackApi } from "../../api/feedback";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { Textarea } from "../../components/ui/textarea";
import { attempt } from "../../lib/attempt";
import { usePressHeld } from "../../store/reach";

type Note = "writing" | "sending" | "failed";

const THANKS = "Thanks, we read every note.";
const DEFAULT_ERROR = "Couldn't send your note. Your words are still here.";

interface FeedbackFormProps {
  intro?: string;
  onSent?: () => void;
  onCancel?: () => void;
}

export function FeedbackForm({ intro, onSent, onCancel }: FeedbackFormProps) {
  const desktopFeedback = window.atlas.feedback;
  const feedbackApi = useFeedbackApi();
  const [words, setWords] = useState("");
  const [includeDiagnostics, setIncludeDiagnostics] = useState(false);
  const [note, setNote] = useState<Note>("writing");
  const [errorDetail, setErrorDetail] = useState<string | null>(null);
  const diagnosticsId = useId();
  const diagnosticsHelpId = useId();
  const sending = note === "sending";
  const waits = usePressHeld();
  const canCancel = !sending || waits;
  const sendings = useRef<AbortController | null>(null);

  const send = async () => {
    const trimmed = words.trim();
    if (!trimmed) return;
    if (desktopFeedback) {
      setNote("sending");
      setErrorDetail(null);
      const sent = await attempt(desktopFeedback.send({ words: trimmed, includeDiagnostics }));
      if (!sent.ok || !sent.value.ok) {
        setErrorDetail(sent.ok && !sent.value.ok ? sent.value.error : null);
        setNote("failed");
        return;
      }
      setWords("");
      setIncludeDiagnostics(false);
      setNote("writing");
      setErrorDetail(null);
      toast(THANKS);
      onSent?.();
      return;
    }
    const going = new AbortController();
    sendings.current = going;
    setNote("sending");
    setErrorDetail(null);
    const sent = await attempt(feedbackApi.tellUs(trimmed, going.signal));
    if (!sent.ok) {
      if (!going.signal.aborted) setNote("failed");
      return;
    }
    setWords("");
    setNote("writing");
    toast(THANKS);
    onSent?.();
  };

  const cancel = () => {
    if (sending) {
      sendings.current?.abort();
      setNote("writing");
      return;
    }
    onCancel?.();
  };

  return (
    <div className="flex flex-col gap-3">
      {intro && <p className="m-0 text-meta text-ink-2">{intro}</p>}
      <Textarea
        aria-label="Your note"
        placeholder="What went well, what broke, or what felt off?"
        size="lines"
        maxLength={MOST_WORDS}
        readOnly={sending}
        value={words}
        onChange={(event) => {
          setWords(event.target.value);
        }}
      />
      {desktopFeedback && (
        <div className="flex items-start gap-2.5 rounded-[10px] border border-hair-2 bg-paper px-3.5 py-2.5">
          <input
            id={diagnosticsId}
            type="checkbox"
            className="mt-0.5 size-4 flex-none cursor-pointer accent-ink"
            checked={includeDiagnostics}
            disabled={sending}
            aria-describedby={diagnosticsHelpId}
            onChange={(event) => setIncludeDiagnostics(event.target.checked)}
          />
          <div className="flex flex-col gap-0.5">
            <label
              htmlFor={diagnosticsId}
              className="cursor-pointer text-meta font-medium text-ink"
            >
              Include desktop &amp; engine logs and device diagnostics
            </label>
            <span id={diagnosticsHelpId} className="text-faint text-ink-3">
              Attaches OS, processor, memory, display, app and runtime versions, plus scrubbed
              desktop and engine logs. Leave off to send only your message.
            </span>
          </div>
        </div>
      )}
      {note === "failed" && (
        <p role="status" className="m-0 text-meta text-ink-2">
          {errorDetail ?? DEFAULT_ERROR}
        </p>
      )}
      <div className="flex justify-end gap-2">
        {(onCancel || (sending && !desktopFeedback)) && (
          <Button
            size="sm"
            disabled={sending && (Boolean(desktopFeedback) || !canCancel)}
            onClick={cancel}
          >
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
  );
}

export function SendFeedbackDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  if (!open) return null;
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="inset-x-0 top-[15vh] mx-auto flex max-h-[75vh] w-[min(480px,calc(100vw-32px))] flex-col gap-3 overflow-y-auto rounded-sheet bg-paper-2 p-5 shadow-pop">
        <DialogTitle className="m-0 font-display text-title">Send Feedback</DialogTitle>
        <FeedbackForm
          intro="Tell us what you think. A few words is plenty."
          onSent={() => onOpenChange(false)}
          onCancel={() => onOpenChange(false)}
        />
      </DialogContent>
    </Dialog>
  );
}
