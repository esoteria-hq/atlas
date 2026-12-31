// Send, Stop, and morphing Voice Chat buttons for the session composer.
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

export interface ComposerVoiceAction {
  /** Label for the voice chat button (e.g. "Talk to Priya Ops" or "Talk live"). */
  label: string;
  /** Whether live two-way voice chat is active on this session. */
  active: boolean;
  /** Whether a voice chat connection is currently starting. */
  starting: boolean;
  /** Start live voice chat when idle, or end it when already active. */
  onToggle: () => void;
}

/** Talking live while there are words in the box, whose main key is then Send. It stands before the
 * other keys, so none of them moves as the first letter is typed. */
export function VoiceSwitch({
  voiceCall,
  disabled,
}: {
  voiceCall: ComposerVoiceAction;
  disabled: boolean;
}) {
  if (voiceCall.active) return null;
  return (
    <Button
      type="button"
      variant="faint"
      size="icon"
      aria-label={voiceCall.label}
      title={voiceCall.label}
      data-voice-call-switch=""
      disabled={disabled || voiceCall.starting}
      onClick={voiceCall.onToggle}
    >
      <Icon name="wave" size="s" />
    </Button>
  );
}

export function SendKey({
  canStop,
  stopping,
  disabled,
  ready,
  onStop,
  voiceCall,
  quiet = false,
}: {
  canStop: boolean;
  stopping: boolean;
  disabled: boolean;
  ready: boolean;
  onStop: () => void;
  voiceCall?: ComposerVoiceAction | undefined;
  /** Something else on the page has the one black key. */
  quiet?: boolean;
}) {
  const main = quiet ? "quiet" : "primary";
  const showSend = !canStop || (ready && !stopping && !disabled);
  const showVoiceAsPrimary = Boolean(voiceCall && !canStop && !ready);

  return (
    <>
      {canStop && (
        <Button
          type="button"
          variant={showSend ? "quiet" : main}
          size="icon"
          aria-label={stopping ? "Stopping" : "Stop"}
          title={stopping ? "Stopping" : "Stop (Esc)"}
          disabled={stopping}
          onClick={(event) => {
            // A Stop that ends at once turns this key into Send before the click is done, which
            // would send the box.
            event.preventDefault();
            onStop();
          }}
        >
          <Icon name="stop" size="s" />
        </Button>
      )}
      {showVoiceAsPrimary && voiceCall ? (
        <Button
          type="button"
          variant={main}
          size="icon"
          aria-label={voiceCall.active ? "End voice chat" : voiceCall.label}
          title={voiceCall.active ? "Voice chat is live (click to end)" : voiceCall.label}
          data-voice-call-start={voiceCall.active ? undefined : ""}
          data-voice-call-active={voiceCall.active ? "" : undefined}
          disabled={disabled || voiceCall.starting}
          onClick={voiceCall.onToggle}
        >
          <Icon name="wave" size="s" />
        </Button>
      ) : (
        showSend && (
          <Button
            type="submit"
            variant={main}
            size="icon"
            aria-label="Send"
            title="Send"
            disabled={disabled || (!ready && !voiceCall)}
          >
            <Icon name="up" size="s" />
          </Button>
        )
      )}
    </>
  );
}
