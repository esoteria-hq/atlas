// The website's voice keys (window.atlas.voice; the desktop's voice is its keys and the capsule):
// DictateKey in a chat box, which types what the rep says into it, and TalkKey in the top bar,
// held (or Ctrl+Shift+Space held while the tab is in front) to work the page by voice as Compose
// over Atlas's window does, a spoken yes deciding an everyday card only, by the engine's rule.
import { useEffect, useRef, useState } from "react";
import type { HeardOutcome, VoiceTake } from "../../preload/bridge";
import { attempt } from "../lib/attempt";
import { Icon } from "./icon";
import { toast } from "./toast";
import { Button } from "./ui/button";

const CANT_HEAR = "Atlas can't hear you here. Allow the microphone for this site, then try again.";

/** Click to talk, click again to type it in. Nothing where the window has no voice of its own. */
export function DictateKey({
  onWords,
  disabled,
}: {
  onWords: (words: string) => void;
  disabled?: boolean;
}) {
  const voice = window.atlas.voice;
  const [take, setTake] = useState<VoiceTake<string> | null>(null);
  const [busy, setBusy] = useState(false);
  if (!voice) return null;
  const listening = take !== null;
  const press = async () => {
    if (busy) return;
    setBusy(true);
    if (take) setTake(null);
    const done = await attempt(
      take
        ? take.stop().then((words) => {
            if (words.trim()) onWords(words.trim());
          })
        : voice.dictate().then(setTake),
    );
    if (!done.ok) {
      setTake(null);
      toast(CANT_HEAR);
    }
    setBusy(false);
  };
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-label={listening ? "Stop and type it in" : "Talk"}
      aria-pressed={listening}
      title={listening ? "Stop and type it in" : "Talk"}
      disabled={disabled || (busy && !listening)}
      onClick={() => void press()}
    >
      {/* Red while it listens, as a recording light is. */}
      <Icon
        name="mic"
        size="s"
        className={listening ? "text-[var(--color-vermilion,#d9452b)]" : undefined}
      />
    </Button>
  );
}

/** Hold to talk to the page; what the words did is said. */
export function TalkKey() {
  const voice = window.atlas.voice;
  const take = useRef<Promise<VoiceTake<HeardOutcome>> | null>(null);
  const [listening, setListening] = useState(false);

  const start = () => {
    if (!voice || take.current) return;
    setListening(true);
    take.current = voice.compose();
    take.current.catch(() => {
      take.current = null;
      setListening(false);
      toast(CANT_HEAR);
    });
  };
  const stop = async () => {
    const going = take.current;
    if (!going) return;
    take.current = null;
    setListening(false);
    try {
      say(await (await going).stop());
    } catch {
      toast("Atlas didn't catch that. Hold the key and say it again.");
    }
  };

  useEffect(() => {
    if (!voice) return;
    const chord = (event: KeyboardEvent) =>
      event.code === "Space" && event.ctrlKey && event.shiftKey;
    const down = (event: KeyboardEvent) => {
      if (!chord(event) || event.repeat) return;
      event.preventDefault();
      start();
    };
    const up = (event: KeyboardEvent) => {
      if (event.code === "Space" || event.key === "Control" || event.key === "Shift") void stop();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  });

  if (!voice) return null;
  return (
    <Button
      type="button"
      variant={listening ? "primary" : "quiet"}
      size="sm"
      aria-pressed={listening}
      title="Hold to talk to Atlas (or hold Ctrl+Shift+Space)"
      onPointerDown={(event) => {
        // Held past the key, the press still ends where the pointer lifts.
        event.currentTarget.setPointerCapture?.(event.pointerId);
        start();
      }}
      onPointerUp={() => void stop()}
      onPointerCancel={() => void stop()}
    >
      <Icon name="mic" size="s" />
      {listening ? "Listening" : "Talk to Atlas"}
    </Button>
  );
}

/** What a press did, said as the capsule says it on the desktop. */
function say(outcome: HeardOutcome): void {
  if (outcome.kind === "acted" || outcome.kind === "refused") toast(outcome.notice);
  else if (outcome.kind === "which")
    toast(`Say ${outcome.phrases.map((phrase) => `“${phrase}”`).join(" or ")}.`);
  else if (outcome.kind === "unhandled") toast("Atlas couldn't take that here. Try again.");
}
