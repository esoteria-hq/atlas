// Video and audio players with 0.5x-2x playback speed and a theme-matched video lightbox modal.
import { useRef, useState } from "react";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "../../components/ui/dialog";
import { cn } from "../../lib/utils";

export const PLAYBACK_SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2] as const;
type PlaybackSpeed = (typeof PLAYBACK_SPEEDS)[number];

type MediaAttach = (shown: HTMLMediaElement | null) => (() => void) | undefined;

function SpeedControl({
  speed,
  onSpeed,
}: {
  speed: PlaybackSpeed;
  onSpeed: (next: PlaybackSpeed) => void;
}) {
  return (
    <div
      role="group"
      aria-label="Playback speed"
      className="inline-flex flex-wrap items-center gap-0.5 rounded-paper bg-paper-2 p-0.5 shadow-(--shadow-line)"
    >
      {PLAYBACK_SPEEDS.map((option) => {
        const active = speed === option;
        return (
          <button
            key={option}
            type="button"
            data-raw="chip"
            aria-pressed={active}
            onClick={() => onSpeed(option)}
            className={cn(
              "inline-flex h-6 cursor-pointer items-center rounded-[6px] px-2 text-faint font-medium tabular-nums transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
              active ? "bg-ink text-paper-2" : "text-ink-2 hover:bg-paper-3 hover:text-ink",
            )}
          >
            {option}×
          </button>
        );
      })}
    </div>
  );
}

export function VideoPlayer({ name, attach }: { name: string; attach: MediaAttach }) {
  const [speed, setSpeed] = useState<PlaybackSpeed>(1);
  const [expanded, setExpanded] = useState(false);
  const speedRef = useRef<PlaybackSpeed>(1);
  const resumeTimeRef = useRef(0);
  const inlineRef = useRef<HTMLVideoElement | null>(null);
  const modalRef = useRef<HTMLVideoElement | null>(null);

  const changeSpeed = (next: PlaybackSpeed) => {
    speedRef.current = next;
    setSpeed(next);
    if (inlineRef.current) inlineRef.current.playbackRate = next;
    if (modalRef.current) modalRef.current.playbackRate = next;
  };

  const openLightbox = () => {
    resumeTimeRef.current = inlineRef.current?.currentTime ?? 0;
    inlineRef.current?.pause();
    setExpanded(true);
  };

  const closeLightbox = () => {
    const time = modalRef.current?.currentTime ?? resumeTimeRef.current;
    modalRef.current?.pause();
    setExpanded(false);
    if (inlineRef.current) {
      inlineRef.current.currentTime = time;
      inlineRef.current.playbackRate = speedRef.current;
    }
  };

  const attachInline = (el: HTMLVideoElement | null) => {
    inlineRef.current = el;
    const cleanup = attach(el);
    if (el) el.playbackRate = speedRef.current;
    return () => {
      cleanup?.();
      inlineRef.current = null;
    };
  };

  const attachModal = (el: HTMLVideoElement | null) => {
    modalRef.current = el;
    const cleanup = attach(el);
    if (el) {
      el.playbackRate = speedRef.current;
      if (resumeTimeRef.current > 0) el.currentTime = resumeTimeRef.current;
    }
    return () => {
      cleanup?.();
      modalRef.current = null;
    };
  };

  return (
    <div className="flex w-full max-w-full flex-col items-center gap-2.5">
      <video
        ref={attachInline}
        aria-label={name}
        controls
        playsInline
        preload="metadata"
        onLoadedMetadata={(event) => {
          event.currentTarget.playbackRate = speedRef.current;
        }}
        className="max-h-[70vh] max-w-full rounded-[6px] bg-paper-3"
      />
      <div className="flex w-full flex-wrap items-center justify-between gap-2">
        <SpeedControl speed={speed} onSpeed={changeSpeed} />
        <Button
          type="button"
          variant="quiet"
          size="sm"
          aria-label="Open video full screen"
          title="Open video full screen"
          onClick={openLightbox}
        >
          <Icon name="expand" size="xs" />
          Full screen
        </Button>
      </div>
      <Dialog
        open={expanded}
        onOpenChange={(open) => {
          if (!open) closeLightbox();
        }}
      >
        <DialogContent
          scrim="blur"
          aria-label={name}
          className="inset-0 flex flex-col bg-paper/95 text-ink"
        >
          <header className="flex flex-none items-center justify-between gap-3 py-3 pr-5 pl-[88px]">
            <DialogTitle className="m-0 min-w-0 truncate text-meta font-medium text-ink">
              {name}
            </DialogTitle>
            <Button
              type="button"
              size="icon-sm"
              variant="quiet"
              aria-label="Close video"
              title="Close (Esc)"
              onClick={closeLightbox}
            >
              <Icon name="x" size="s" />
            </Button>
          </header>
          <div
            className="flex min-h-0 flex-1 items-center justify-center px-6 py-4"
            onClick={(event) => {
              if (event.target === event.currentTarget) closeLightbox();
            }}
          >
            <video
              ref={attachModal}
              aria-label={name}
              controls
              playsInline
              onLoadedMetadata={(event) => {
                event.currentTarget.playbackRate = speedRef.current;
                if (resumeTimeRef.current > 0)
                  event.currentTarget.currentTime = resumeTimeRef.current;
              }}
              className="max-h-[calc(100dvh-160px)] max-w-full rounded-[10px] bg-paper-2 shadow-(--shadow-pop)"
            />
          </div>
          <footer className="flex flex-none justify-center pb-5">
            <SpeedControl speed={speed} onSpeed={changeSpeed} />
          </footer>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function AudioPlayer({ name, attach }: { name: string; attach: MediaAttach }) {
  const [speed, setSpeed] = useState<PlaybackSpeed>(1);
  const speedRef = useRef<PlaybackSpeed>(1);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const changeSpeed = (next: PlaybackSpeed) => {
    speedRef.current = next;
    setSpeed(next);
    if (audioRef.current) audioRef.current.playbackRate = next;
  };

  const attachAudio = (el: HTMLAudioElement | null) => {
    audioRef.current = el;
    const cleanup = attach(el);
    if (el) el.playbackRate = speedRef.current;
    return () => {
      cleanup?.();
      audioRef.current = null;
    };
  };

  return (
    <div className="flex w-full max-w-[540px] flex-col gap-2.5 rounded-paper bg-paper-2 p-4 shadow-(--shadow-line)">
      <audio
        ref={attachAudio}
        aria-label={`Play ${name}`}
        controls
        onLoadedMetadata={(event) => {
          event.currentTarget.playbackRate = speedRef.current;
        }}
        className="w-full"
      />
      <div className="flex items-center justify-start">
        <SpeedControl speed={speed} onSpeed={changeSpeed} />
      </div>
    </div>
  );
}
