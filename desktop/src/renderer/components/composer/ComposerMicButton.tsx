// The composer's mic: click to dictate into the box, click again to type the words in. It listens
// in the window itself, on the desktop and the website alike, and never opens the capsule.
import { useInlineDictate } from "./use-inline-dictate";
import { Icon } from "../icon";
import { Button } from "../ui/button";

const STATUS_WORDS = {
  idle: "",
  starting: "Opening the microphone",
  listening: "Listening",
  finishing: "Typing what you said",
} as const;

export function ComposerMicButton({
  onTranscript,
  disabled = false,
}: {
  onTranscript: (text: string) => void;
  disabled?: boolean | undefined;
}) {
  const { status, level, partial, toggle } = useInlineDictate({ onTranscript });
  const listening = status === "listening";
  const label = listening ? "Stop dictating" : "Dictate";
  return (
    <span className="relative inline-flex">
      {listening && (
        <span
          aria-hidden="true"
          data-level={level}
          className="pointer-events-none absolute inset-0 rounded-full bg-rec/15 transition-transform duration-100"
          style={{ transform: `scale(${1 + level * 0.5})` }}
        />
      )}
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={label}
        aria-pressed={listening}
        title={label}
        disabled={disabled || status === "finishing"}
        onClick={toggle}
      >
        <Icon name="mic" size="s" className={status === "idle" ? undefined : "text-rec"} />
      </Button>
      {listening && partial && (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute right-0 bottom-full z-10 mb-1.5 max-w-[280px] truncate rounded-inset bg-paper px-2 py-1 text-faint text-ink-2 shadow-pop"
        >
          {partial}
        </span>
      )}
      {status !== "idle" && (
        <span role="status" className="sr-only">
          {STATUS_WORDS[status]}
        </span>
      )}
    </span>
  );
}
