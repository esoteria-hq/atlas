// Voice keys: DictateKey in a chat box (works on both desktop via /voice/dictate and web via
// window.atlas.voice), and TalkKey in the website's top bar to work the page by voice.
import { use, useEffect, useRef, useState } from "react";
import type { HeardOutcome, VoiceTake } from "../../preload/bridge";
import { EngineContext } from "../api/engine-context";
import { attempt } from "../lib/attempt";
import { startInlineDictate } from "../lib/inline-dictate";
import { every } from "../lib/timers";
import { Icon } from "./icon";
import { toast } from "./toast";
import { Button } from "./ui/button";

const CANT_HEAR = "Atlas can't hear you here. Check your microphone permission, then try again.";

function formatElapsed(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

/** Click to talk, click again to type it in. Works on web (`window.atlas.voice`) and Electron
 * desktop (streaming PCM16 to the active engine's `/voice/dictate`). */
export function DictateKey({
  onWords,
  disabled,
}: {
  onWords: (words: string) => void;
  disabled?: boolean | undefined;
}) {
  const voice = window.atlas.voice;
  const engine = use(EngineContext);
  const [take, setTake] = useState<VoiceTake<string> | null>(null);
  const [busy, setBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const activeTake = useRef<VoiceTake<string> | null>(null);
  const listening = take !== null;

  useEffect(() => {
    if (!listening) return;
    return every(1000, () => setSeconds((current) => current + 1));
  }, [listening]);

  useEffect(
    () => () => {
      activeTake.current?.cancel();
      activeTake.current = null;
    },
    [],
  );

  if (!voice && !engine) return null;

  const press = async () => {
    if (busy) return;
    setBusy(true);
    if (take) {
      activeTake.current = null;
      setTake(null);
      const done = await attempt(
        take.stop().then((words) => {
          if (words.trim()) onWords(words.trim());
        }),
      );
      if (!done.ok) toast(CANT_HEAR);
      setBusy(false);
      return;
    }
    setSeconds(0);
    const startTake = () => {
      if (voice) return voice.dictate();
      if (engine) return startInlineDictate(engine);
      return Promise.reject(new Error("Atlas can't hear right now."));
    };
    const done = await attempt(
      startTake().then((opened) => {
        activeTake.current = opened;
        setTake(opened);
      }),
    );
    if (!done.ok) {
      activeTake.current = null;
      setTake(null);
      toast(CANT_HEAR);
    }
    setBusy(false);
  };

  if (listening) {
    return (
      <button
        type="button"
        data-raw="chip"
        aria-label="Stop and type it in"
        aria-pressed
        title="Stop and type it in"
        disabled={disabled}
        onClick={() => void press()}
        className="inline-flex h-8 flex-none items-center gap-1.5 rounded-full border border-hair-2 bg-paper px-2.5 text-faint font-medium text-rec tabular-nums transition-colors hover:bg-paper-3 disabled:pointer-events-none disabled:opacity-50"
      >
        <Icon name="mic" size="s" className="text-rec" />
        <span>{formatElapsed(seconds)}</span>
      </button>
    );
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-label="Talk"
      aria-pressed={false}
      title="Talk"
      disabled={disabled || busy}
      onClick={() => void press()}
    >
      <Icon name="mic" size="s" />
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

function say(outcome: HeardOutcome): void {
  if (outcome.kind === "acted" || outcome.kind === "refused") toast(outcome.notice);
  else if (outcome.kind === "which")
    toast(`Say ${outcome.phrases.map((phrase) => `“${phrase}”`).join(" or ")}.`);
  else if (outcome.kind === "unhandled") toast("Atlas couldn't take that here. Try again.");
}
