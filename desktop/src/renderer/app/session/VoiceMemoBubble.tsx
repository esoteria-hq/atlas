// A voice memo Atlas sent, as Grok Bot's memo bubble plays it: Play speaks the memo stretch by
// stretch (`voice_memo.segments`, then each stretch's speech from `voice_memo.audio`, the next one
// fetched while this one plays), a seek bar and the words under it, the word being spoken marked
// (estimated from the time played, as Grok Bot's is without word times) and a pressed word played
// from (docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md).
import { useEffect, useRef, useState } from "react";
import type { VoiceMemoSegmentsResult } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useEngine } from "../../api/engine-context";
import { cn } from "../../lib/utils";

type Playing = "idle" | "preparing" | "playing" | "paused";

const decoded = (data: string) => Uint8Array.from(atob(data), (c) => c.charCodeAt(0));

/** Where in each stretch's words the next starts, counting the space between them. */
function startsOf(segments: string[]): number[] {
  const starts: number[] = [];
  let start = 0;
  for (const words of segments) {
    starts.push(start);
    start += words.length + 1;
  }
  return starts;
}

/** The index of the last of the ascending `starts` at or before `at`; -1 when none is. */
const lastAtOrBefore = (starts: number[], at: number) =>
  starts.filter((start) => start <= at).length - 1;

/** Resolves once the element knows how long its audio runs. */
const measured = (element: HTMLAudioElement) =>
  Number.isFinite(element.duration)
    ? Promise.resolve()
    : new Promise<void>((resolve) =>
        element.addEventListener("loadedmetadata", () => resolve(), { once: true }),
      );

export function VoiceMemoBubble({
  sessionId,
  callId,
  content,
}: {
  sessionId: string;
  callId: string;
  content: string;
}) {
  const engine = useEngine();
  const audio = useRef<HTMLAudioElement>(null);
  const stretches = useRef<Promise<VoiceMemoSegmentsResult> | null>(null);
  const speeches = useRef(new Map<number, Promise<string>>());
  const [playing, setPlaying] = useState<Playing>("idle");
  const [read, setRead] = useState<VoiceMemoSegmentsResult | null>(null);
  const [at, setAt] = useState({ segment: 0, fraction: 0 });
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    const made = speeches.current;
    return () => {
      for (const url of made.values()) void url.then(URL.revokeObjectURL, () => undefined);
    };
  }, []);

  const segmentsOf = () => {
    stretches.current =
      stretches.current ??
      engine
        .request("voice_memo.segments", { session_id: sessionId, tool_call_id: callId })
        .then((answer) => {
          setRead(answer);
          return answer;
        });
    stretches.current.catch(() => (stretches.current = null));
    return stretches.current;
  };

  const speechOf = (segment: number) => {
    let url = speeches.current.get(segment);
    if (!url) {
      url = engine
        .request("voice_memo.audio", { session_id: sessionId, tool_call_id: callId, segment })
        .then(({ data, media_type }) =>
          URL.createObjectURL(new Blob([decoded(data)], { type: media_type })),
        );
      url.catch(() => speeches.current.delete(segment));
      speeches.current.set(segment, url);
    }
    return url;
  };

  const playFrom = async (segment: number, fraction: number) => {
    const element = audio.current;
    if (!element) return;
    setPlaying("preparing");
    setProblem(null);
    try {
      const { segments } = await segmentsOf();
      const source = await speechOf(segment);
      if (element.dataset.segment !== String(segment)) {
        element.src = source;
        element.dataset.segment = String(segment);
      }
      setAt({ segment, fraction });
      if (fraction > 0) {
        await measured(element);
        element.currentTime = fraction * element.duration;
      }
      await element.play();
      setPlaying("playing");
      if (segment + 1 < segments.length) speechOf(segment + 1).catch(() => undefined);
    } catch (error) {
      setPlaying("idle");
      setProblem(error instanceof Error ? error.message : "The memo couldn't be played.");
    }
  };

  const toggle = () => {
    const element = audio.current;
    if (!element || playing === "preparing") return;
    if (playing === "playing") {
      element.pause();
      setPlaying("paused");
    } else if (playing === "paused") {
      void element.play().then(() => setPlaying("playing"));
    } else void playFrom(0, 0);
  };

  const ended = () => {
    const next = at.segment + 1;
    if (read && next < read.segments.length) void playFrom(next, 0);
    else {
      setPlaying("idle");
      setAt({ segment: 0, fraction: 0 });
    }
  };

  const played = () => {
    const element = audio.current;
    if (!element || !Number.isFinite(element.duration) || element.duration <= 0) return;
    setAt((now) => ({ ...now, fraction: element.currentTime / element.duration }));
  };

  // The memo's words, each with where it starts in the words as spoken (one space between).
  const said = content.trim().split(/\s+/);
  const saidStarts = startsOf(said);
  const words = said.map((word, index) => ({ word, start: saidStarts[index] ?? 0 }));
  const spoken = read ? read.segments.join(" ").length : 0;
  const starts = read ? startsOf(read.segments) : [];
  const position =
    read && playing !== "idle"
      ? (starts[at.segment] ?? 0) + at.fraction * (read.segments[at.segment]?.length ?? 0)
      : null;
  const current =
    position === null
      ? -1
      : lastAtOrBefore(
          words.map((placed) => placed.start),
          position,
        );

  /** Play from `character` of the words as spoken. */
  const seek = async (character: number) => {
    const { segments } = await segmentsOf();
    const all = startsOf(segments);
    const segment = lastAtOrBefore(all, character);
    const length = segments[segment]?.length ?? 0;
    if (segment < 0 || character > (all[segment] ?? 0) + length) return;
    await playFrom(segment, length ? (character - (all[segment] ?? 0)) / length : 0);
  };

  return (
    <div className="flex min-w-[16rem] flex-col gap-2" data-voice-memo="">
      <div className="flex items-center gap-2">
        <Button
          variant="primary"
          size="icon"
          onClick={toggle}
          aria-busy={playing === "preparing"}
          aria-label={
            playing === "playing"
              ? "Pause voice memo"
              : playing === "preparing"
                ? "Preparing voice memo"
                : "Play voice memo"
          }
          className="flex-none"
        >
          <Icon name={playing === "playing" ? "pause" : "play"} size="s" />
        </Button>
        <input
          type="range"
          min={0}
          max={1000}
          aria-label="Voice memo position"
          value={position === null || !spoken ? 0 : Math.round((position / spoken) * 1000)}
          onChange={(event) => void seek((Number(event.target.value) / 1000) * spoken)}
          disabled={!read}
          className="min-w-0 flex-1 accent-ink"
        />
      </div>
      <p className="m-0 text-ink-2">
        {words.map((placed, index) => (
          <span key={placed.start}>
            {index > 0 && " "}
            <span
              onClick={() => void seek(placed.start)}
              aria-current={index === current ? "true" : undefined}
              className={cn(
                "cursor-pointer rounded-[4px]",
                index === current && "bg-paper-2 text-ink",
              )}
            >
              {placed.word}
            </span>
          </span>
        ))}
      </p>
      {read?.truncated && (
        <p className="m-0 text-faint text-ink-3">The rest of this memo is too long to play.</p>
      )}
      {problem && (
        <p role="alert" className="m-0 text-faint text-ink-3">
          {problem}
        </p>
      )}
      <audio ref={audio} onEnded={ended} onTimeUpdate={played} hidden />
    </div>
  );
}
