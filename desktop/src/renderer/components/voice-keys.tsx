// Voice keys: inline live-streaming DictateKey in a chat box (desktop via /voice/dictate and web
// via window.atlas.voice), plus TalkKey in the website's top bar to work the page by voice.
import {
  type KeyboardEvent as ReactKeyboardEvent,
  type RefObject,
  use,
  useEffect,
  useRef,
  useState,
} from "react";
import type { HeardOutcome, VoiceStatusKind, VoiceTake } from "../../preload/bridge";
import { EngineContext } from "../api/engine-context";
import { attempt } from "../lib/attempt";
import { startInlineDictate } from "../lib/inline-dictate";
import { every, nextFrame } from "../lib/timers";
import { $hearing } from "../store/orb-seat";
import { beginDictationActivity } from "../store/read-aloud";
import { Icon } from "./icon";
import { toast } from "./toast";
import { Button } from "./ui/button";

const CANT_HEAR = "Atlas can't hear you here. Check your microphone permission, then try again.";

/** Joins spoken words onto existing text with a single separating space when needed. */
function joinDictated(base: string, spoken: string): string {
  const trimmed = spoken.trim();
  if (!trimmed) return base;
  return base ? `${base.trimEnd()} ${trimmed}` : trimmed;
}

/** Handles inline dictation keys (Cmd/Ctrl+D to toggle, Escape to cancel); true when handled. */
export function handleDictateKeyDown(
  event: ReactKeyboardEvent,
  dictate: Pick<InlineDictateController, "listening" | "toggle" | "cancel">,
): boolean {
  if (
    (event.metaKey || event.ctrlKey) &&
    !event.altKey &&
    !event.shiftKey &&
    event.key.toLowerCase() === "d"
  ) {
    event.preventDefault();
    dictate.toggle();
    return true;
  }
  if (event.key === "Escape" && dictate.listening) {
    event.preventDefault();
    event.stopPropagation();
    dictate.cancel();
    return true;
  }
  return false;
}

function formatElapsed(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function errorMessageOf(caught: unknown): string {
  if (caught instanceof Error && caught.message.trim()) {
    const msg = caught.message.trim();
    if (msg !== "no_microphone" && msg !== "capture_cancelled") return msg;
  }
  return CANT_HEAR;
}

interface InlineDictateController {
  available: boolean;
  listening: boolean;
  warming: boolean;
  busy: boolean;
  seconds: number;
  level: number;
  toggle: () => void;
  stop: () => Promise<string | null>;
  cancel: () => void;
}

/** Manages one inline live-streaming dictation take directly inside a prompt text box. */
export function useInlineDictate({
  text,
  setText,
  disabled,
  fieldRef,
  onCommitted,
}: {
  text: string;
  setText: (next: string) => void;
  disabled?: boolean | undefined;
  fieldRef?: RefObject<HTMLTextAreaElement | null> | undefined;
  onCommitted?: ((next: string) => void) | undefined;
}): InlineDictateController {
  const voice = window.atlas.voice;
  const engine = use(EngineContext);
  const [take, setTake] = useState<VoiceTake<string> | null>(null);
  const [warming, setWarming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);

  const activeTake = useRef<VoiceTake<string> | null>(null);
  const busyRef = useRef(false);
  const baseRef = useRef("");
  const textRef = useRef(text);
  const setTextRef = useRef(setText);
  const fieldRefLatest = useRef(fieldRef);
  const onCommittedRef = useRef(onCommitted);
  useEffect(() => {
    textRef.current = text;
    setTextRef.current = setText;
    fieldRefLatest.current = fieldRef;
    onCommittedRef.current = onCommitted;
  });

  const listening = take !== null;

  useEffect(() => {
    if (!listening) return;
    return beginDictationActivity();
  }, [listening]);

  useEffect(() => {
    if (!listening || warming) return;
    return every(1000, () => setSeconds((current) => current + 1));
  }, [listening, warming]);

  useEffect(
    () => () => {
      activeTake.current?.cancel();
      activeTake.current = null;
    },
    [],
  );

  // The orb in the box hears it too (components/orb/orb-hand.ts).
  useEffect(() => {
    if (!listening) return;
    return () => $hearing.set(null);
  }, [listening]);
  useEffect(() => {
    if (listening) $hearing.set(level);
  }, [listening, level]);

  const scrollFieldToTail = () => {
    nextFrame(() => {
      const target = fieldRefLatest.current?.current;
      if (target) target.scrollTop = target.scrollHeight;
    });
  };

  const start = async () => {
    if (disabled || busyRef.current || activeTake.current) return;
    if (!voice && !engine) return;
    busyRef.current = true;
    setBusy(true);
    setWarming(false);
    setSeconds(0);
    setLevel(0);
    baseRef.current = textRef.current;

    const onPartial = (partial: string) => {
      if (!activeTake.current) return;
      setWarming(false);
      const next = joinDictated(baseRef.current, partial);
      setTextRef.current(next);
      scrollFieldToTail();
    };
    const onStatus = (status: VoiceStatusKind) => {
      if (!activeTake.current) return;
      setWarming(status === "warming");
    };
    const onError = (message: string) => {
      if (!activeTake.current) return;
      activeTake.current = null;
      setTake(null);
      setWarming(false);
      setLevel(0);
      setTextRef.current(baseRef.current);
      toast(message || CANT_HEAR);
    };

    const startTake = () => {
      if (voice) return voice.dictate(setLevel, onPartial, onStatus);
      if (engine)
        return startInlineDictate(engine, { onPartial, onLevel: setLevel, onStatus, onError });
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
      setWarming(false);
      setLevel(0);
      toast(errorMessageOf(done.error));
    }
    busyRef.current = false;
    setBusy(false);
  };

  const stop = async (): Promise<string | null> => {
    const current = activeTake.current;
    if (!current || busyRef.current) return null;
    busyRef.current = true;
    setBusy(true);
    activeTake.current = null;
    setTake(null);
    setWarming(false);
    setLevel(0);
    const done = await attempt(current.stop());
    busyRef.current = false;
    setBusy(false);
    if (!done.ok) {
      setTextRef.current(baseRef.current);
      toast(errorMessageOf(done.error));
      return null;
    }
    const next = joinDictated(baseRef.current, done.value);
    setTextRef.current(next);
    scrollFieldToTail();
    onCommittedRef.current?.(next);
    return next;
  };

  const cancel = () => {
    const current = activeTake.current;
    if (!current) return;
    activeTake.current = null;
    setTake(null);
    setWarming(false);
    setLevel(0);
    current.cancel();
    setTextRef.current(baseRef.current);
  };

  const toggle = () => {
    if (activeTake.current) void stop();
    else void start();
  };

  return {
    available: Boolean(voice || engine),
    listening,
    warming,
    busy,
    seconds,
    level,
    toggle,
    stop,
    cancel,
  };
}

const BAR_WEIGHTS = [0.55, 1, 0.78, 0.45] as const;

/** Click to dictate inline (monochrome, no capsule); click stop or press Cmd/Ctrl+D to commit. */
export function DictateKey(
  props:
    | { controller: InlineDictateController; disabled?: boolean | undefined }
    | { onWords: (words: string) => void; disabled?: boolean | undefined },
) {
  if ("controller" in props) {
    return <DictateControls controller={props.controller} disabled={props.disabled} />;
  }
  return <StandaloneDictateKey onWords={props.onWords} disabled={props.disabled} />;
}

function StandaloneDictateKey({
  onWords,
  disabled,
}: {
  onWords: (words: string) => void;
  disabled?: boolean | undefined;
}) {
  const controller = useInlineDictate({
    text: "",
    setText: () => undefined,
    disabled,
    onCommitted: (words) => {
      if (words.trim()) onWords(words.trim());
    },
  });
  return <DictateControls controller={controller} disabled={disabled} />;
}

function DictateControls({
  controller,
  disabled,
}: {
  controller: InlineDictateController;
  disabled?: boolean | undefined;
}) {
  if (!controller.available) return null;

  if (controller.listening) {
    const energy = Math.min(1, Math.max(0.18, controller.level * 4));
    return (
      <div className="inline-flex flex-none items-center gap-1">
        <button
          type="button"
          data-raw="chip"
          aria-label="Cancel dictation"
          title="Cancel dictation (Esc)"
          disabled={disabled}
          onClick={controller.cancel}
          className="inline-flex h-8 flex-none items-center rounded-[10px] px-2 text-faint font-medium text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink disabled:pointer-events-none disabled:opacity-50"
        >
          Cancel
        </button>
        <button
          type="button"
          data-raw="chip"
          aria-label="Stop and type it in"
          aria-pressed
          title="Stop dictation (⌘D)"
          disabled={disabled}
          onClick={controller.toggle}
          className="inline-flex h-8 flex-none items-center gap-1.5 rounded-[10px] border border-hair bg-paper px-2.5 text-faint font-medium text-ink transition-colors hover:bg-paper-3 disabled:pointer-events-none disabled:opacity-50"
        >
          <span aria-hidden="true" className="inline-flex h-3 items-center gap-[2px]">
            {BAR_WEIGHTS.map((weight, index) => (
              <span
                key={index}
                className="w-[2px] rounded-full bg-ink transition-[height] duration-75"
                style={{ height: `${Math.round(3 + energy * weight * 9)}px` }}
              />
            ))}
          </span>
          <span>{controller.warming ? "Warming…" : formatElapsed(controller.seconds)}</span>
          <Icon name="stop" size="xs" className="text-ink" />
        </button>
      </div>
    );
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      aria-label="Talk"
      aria-pressed={false}
      title="Start voice input (⌘D)"
      disabled={disabled || controller.busy}
      onClick={controller.toggle}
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

  useEffect(() => {
    if (!listening) return;
    return beginDictationActivity();
  }, [listening]);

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
