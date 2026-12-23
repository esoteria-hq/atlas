// The capsule: the thin ink bar for every press, the sheet above it, and its open and exit.
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { guardKeys } from "../../components/fresh-press-guard";
import "./capsule-tokens.css";
import "./capsule.css";
import "./sheet.css";
import "./exit.css";
import "./capsule-v5.css";
import "./meeting.css";
import { Sheet } from "./ComposeViews";
import { writingStatus } from "../../../shared/writing-words";
import { WritingBar } from "./Writing";
import { CuePlayer } from "./cue-player";
import { MeetingCheckIn } from "./MeetingViews";
import { Microphone } from "./microphone";
import { CapsuleOrb, type CapsuleOrbState } from "./orb/CapsuleOrb";
import { CapsuleLine, HeardLine } from "./CapsuleLine";
import { SheetMark } from "./sheet-parts";
import { isBead, type Shown, type Stage, useStage } from "./stage";
import { useComposeKey } from "../../lib/compose-key";
import { nextFrame } from "../../lib/timers";
import { noticeWords } from "../../../shared/notice-words";
import { OUT_OF_REACH } from "../../../shared/reach";
import { BAR_COUNT, WaveDriver } from "./wave";

const BAR_INDICES: readonly number[] = Array.from({ length: BAR_COUNT }, (_, i) => i);

/** `#root`'s padding in capsule.css: room for the light over the stack and the shadow under it. */
export const ROOM_PX = 40 + 38;

export function orbStateFor(view: Shown): CapsuleOrbState {
  switch (view.kind) {
    case "meeting-offer":
      return "idle";
    case "meeting-check-in":
      return "listening";
    case "screen-control":
      return view.suspended ? "idle" : "working";
    case "listening":
      return "listening";
    case "working":
      return view.going ? "working" : "thinking";
    case "writing":
      return view.stage === "working" ? "working" : "idle";
    case "answer":
      return view.streaming ? "working" : "idle";
    case "questions":
    case "point-ask":
    case "notice":
    case "done":
      return "idle";
  }
}

export function orbSaysFor(view: Shown): string | undefined {
  if (view.kind === "answer" && view.card?.waiting) return "Atlas is waiting for you";
  if (view.kind === "writing" && view.stage !== "working") return "Atlas";
  return undefined;
}

const TEACH = { hold: "Speak, then let go", tap: "Speak, then tap again" } as const;

function NamedKey({
  how = "Hold",
  caps,
  then,
}: {
  how?: "Hold" | "Tap" | undefined;
  caps: readonly string[];
  then: string;
}) {
  return (
    <span className="capsule-named-key" aria-label={`${how} ${caps.join(" ")} ${then}`}>
      <span aria-hidden="true">{how}</span>
      {caps.map((cap) => (
        <kbd key={cap} className="capsule-cap" aria-hidden="true">
          {cap}
        </kbd>
      ))}
      <span aria-hidden="true">{then}</span>
    </span>
  );
}

function voiceLabel(view: Shown): string {
  if (view.kind !== "listening" && view.kind !== "working") return "";
  if (view.kind === "listening" && view.bead) return "";
  if (view.mode === "ask") return "Ask Atlas";
  if (view.mode === "dictate") return view.app ? `Dictate in ${view.app}` : "Dictate";
  return "";
}

export function spokenFor(view: Shown): string {
  switch (view.kind) {
    case "listening":
      if (view.pointed) return `Pointed at ${view.pointed.label}. Listening.`;
      if (view.mode && !view.bead) return `${voiceLabel(view)}. Listening.`;
      return view.under ? "" : "Listening";
    case "working": {
      if (view.line) return view.line.replace(/…$/, "");
      const label = voiceLabel(view);
      return label ? `${label}. Working.` : "";
    }
    case "writing":
      return writingStatus(view);
    case "done":
      return view.words ?? "Done";
    case "notice":
      return noticeWords(view);
    case "answer": {
      if (view.streaming) return "";
      const card = view.card;
      if (card?.waiting && card.unreached) return `${card.summary}. ${OUT_OF_REACH}`;
      if (card?.waiting && !card.asked) return `${card.summary}. Needs a click.`;
      if (card?.waiting)
        return `${card.summary}. Say ${card.clickOnly || !card.asked ? "Not now" : `${card.yes} or Not now`}.`;
      if (card?.outcome) return card.outcome;
      if (view.text && view.seen)
        return view.seen.mark === "eye"
          ? `Answer ready. ${view.seen.label}.`
          : `Answer ready. ${view.seen.words}`;
      return view.text ? "Answer ready" : (view.line ?? "");
    }
    case "questions":
      return view.questions[0] ? `Atlas asks: ${view.questions[0].question}` : "";
    case "point-ask":
      return "typeId" in view
        ? "Type your question for Atlas."
        : `Pointed at ${view.label}. Type or speak to ask Atlas.`;
    case "meeting-offer":
      return `${view.title}. Record audio?`;
    case "meeting-check-in":
      return "Still in the meeting?";
    case "screen-control":
      return view.suspended
        ? "Screen control paused for approval."
        : `Atlas is controlling your screen. Press ${view.shortcut} or Stop to abort.`;
  }
}

const cardWaiting = (view: Shown): boolean => view.kind === "answer" && Boolean(view.card?.waiting);

const closingOf = (stage: Stage): string | undefined =>
  stage.kind === "closing"
    ? stage.fast
      ? "fast"
      : stage.withSheet
        ? "with-sheet"
        : "alone"
    : undefined;

function PointFinishCaps() {
  const composeKey = useComposeKey();
  if (!composeKey) return null;
  return (
    <span className="capsule-point-caps" aria-hidden="true">
      {composeKey.caps.map((cap) => (
        <kbd key={cap} className="capsule-cap">
          {cap}
        </kbd>
      ))}
    </span>
  );
}

export function Capsule() {
  useEffect(() => guardKeys(window), []);
  const { stage, opening, unfurling, hear } = useStage();
  const [wave] = useState(() => new WaveDriver());
  const [bindWave] = useState(() => (el: HTMLElement | null) => wave.bind(el));
  const [micLive, setMicLive] = useState(false);
  // useState, not memo: React may drop a cached value, and a new microphone mid-take loses the
  // take.
  const [microphone] = useState(
    () =>
      new Microphone({
        onPcm: (pcm) => wave.push(pcm),
        onRelease: () => wave.release(),
        onLive: () => {
          setMicLive(true);
          wave.setListening(true);
        },
      }),
  );
  const [cues] = useState(() => new CuePlayer());
  const stack = useReportedHeight(stage);
  const view = stage.view;
  const up = stage.kind === "up";
  useGlass(up);

  useEffect(() => {
    document.documentElement.classList.add("capsule-shell");
    microphone.warm();
    const offView = window.atlas.capsule.onView((next) => {
      hear(next);
      if (next.kind === "hidden" && next.closing) wave.freeze();
      else if (next.kind === "listening") wave.unfreeze();
      else wave.reset();
    });
    const offMic = window.atlas.capsule.onMic((command) => {
      setMicLive(false);
      if (command.kind === "open") {
        wave.reset();
        void microphone.open(command.takeId);
      } else microphone.stop(command.kind, command.takeId);
    });
    const offCue = window.atlas.capsule.onCue((kind) => cues.play(kind));
    const offSounds = window.atlas.capsule.onSounds?.((on) => {
      cues.on = on;
    });
    window.atlas.capsule.act({ kind: "ready" });
    return () => {
      offView();
      offMic();
      offCue();
      offSounds?.();
      microphone.stop("drop");
      wave.dispose();
    };
  }, [microphone, cues, hear, wave]);

  const listening = up && view.kind === "listening";
  const spoken = up ? spokenFor(view) : "";
  const bead = isBead(view);
  const label = voiceLabel(view);
  const keyBead = view.kind === "listening" && view.bead === true;
  useEffect(() => {
    if (!up || !keyBead) return;
    return nextFrame(() => window.atlas.capsule.act({ kind: "painted", view: "bead" }));
  }, [up, keyBead]);
  return (
    <div
      className="capsule-stack"
      ref={stack}
      data-rest={stage.kind === "parked" || undefined}
      data-closing={closingOf(stage)}
      aria-hidden={!up || undefined}
    >
      <span className="capsule-said" role="status" aria-live="polite">
        {spoken}
      </span>
      {stage.kind !== "parked" && <Sheet view={view} />}
      <div
        className="capsule"
        data-view={view.kind}
        data-opening={opening || undefined}
        data-bead={bead || undefined}
        data-closed={
          bead ||
          (view.kind === "working" && !label && !view.line && !view.heard && !view.pointed) ||
          (view.kind === "done" && !view.words) ||
          undefined
        }
        data-pointed={
          ((view.kind === "listening" || view.kind === "working") && view.pointed && !bead) ||
          undefined
        }
        data-going={(view.kind === "working" && view.going) || undefined}
        data-card-waiting={cardWaiting(view) || undefined}
        data-mic={listening && !micLive ? "opening" : undefined}
      >
        <span className="capsule-mark">
          <CapsuleOrb
            state={orbStateFor(view)}
            says={orbSaysFor(view)}
            paused={stage.kind === "parked"}
            voice={listening && micLive ? wave.voice : null}
          />
          {view.kind === "done" && (
            <span className="capsule-check" aria-hidden="true">
              <SheetMark name="done" />
            </span>
          )}
        </span>
        {label && (
          <span className="capsule-line capsule-mode" aria-hidden="true" title={label}>
            {label}
          </span>
        )}
        {view.kind === "meeting-check-in" ? (
          <MeetingCheckIn view={view} />
        ) : view.kind === "screen-control" ? (
          <>
            <span className="capsule-notice">
              {view.suspended ? "Screen control paused" : "Controlling screen"} · {view.shortcut}
            </span>
            <button
              type="button"
              className="capsule-key"
              aria-label="Stop screen control"
              onClick={() => window.atlas.capsule.act({ kind: "screen-control-stop" })}
            >
              Stop
            </button>
          </>
        ) : view.kind === "point-ask" ? (
          <span className="capsule-notice">
            {"typeId" in view ? "Ask Atlas" : "Point and Chat"}
          </span>
        ) : view.kind === "notice" ? (
          <>
            <span className="capsule-notice">
              {view.caps ? (
                <NamedKey how={view.how} caps={view.caps} then={view.text} />
              ) : (
                view.text
              )}
            </span>
            {view.act && (
              <button
                type="button"
                className="capsule-key"
                onClick={() => window.atlas.capsule.act({ kind: "notice-act" })}
              >
                {view.act.label}
              </button>
            )}
          </>
        ) : view.kind === "done" ? (
          view.words && (
            <span className="capsule-line" aria-hidden="true">
              <span className="capsule-line-words">{view.words}</span>
            </span>
          )
        ) : view.kind === "working" ? (
          <>
            {view.pointed && (
              <span className="capsule-point-working" aria-hidden="true">
                <img className="capsule-point-thumb" src={view.pointed.thumbnail} alt="" />
              </span>
            )}
            {view.line ? (
              <CapsuleLine
                key={String(view.going)}
                words={view.line}
                going={view.going}
                escNow={view.escNow === true}
              />
            ) : (
              view.heard && <HeardLine words={view.heard} />
            )}
          </>
        ) : bead ? null : view.kind === "writing" ? (
          <WritingBar key={`${view.id}:${view.stage}`} view={view} />
        ) : (
          <>
            {view.kind === "listening" && view.pointed && (
              <button
                type="button"
                className="capsule-point-dock"
                aria-label={`Picked ${view.pointed.label}. Click to pick again`}
                title="Click to pick a different area"
                onClick={() => window.atlas.capsule.act({ kind: "point-repick" })}
              >
                <img className="capsule-point-thumb" src={view.pointed.thumbnail} alt="" />
                <span className="capsule-point-size">{view.pointed.sizeLabel}</span>
              </button>
            )}
            <span className="capsule-lane" aria-hidden="true" data-opening={unfurling || undefined}>
              <span className="capsule-wave" ref={bindWave}>
                {BAR_INDICES.map((i) => (
                  <span key={i} className="capsule-bar" />
                ))}
              </span>
            </span>
            {view.kind === "listening" && view.pointed && <PointFinishCaps />}
            {view.kind === "listening" && !view.pointed && view.teach && (
              <span className="capsule-line" data-teach="">
                {TEACH[view.teach]}
              </span>
            )}
            {view.kind === "listening" &&
              view.canPoint &&
              view.typeId &&
              !view.pointed &&
              !view.bead && (
                <button
                  type="button"
                  className="capsule-key"
                  onClick={() => {
                    if (view.typeId)
                      window.atlas.capsule.act({ kind: "type-start", id: view.typeId });
                  }}
                >
                  Type
                </button>
              )}
            {view.kind === "listening" && !view.pointed && view.canPoint && (
              <button
                type="button"
                className="capsule-key capsule-point-key"
                aria-label="Point at screen"
                onClick={() => window.atlas.capsule.act({ kind: "point-start" })}
              >
                <svg
                  width="12"
                  height="12"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  aria-hidden="true"
                >
                  <circle cx="12" cy="12" r="7" />
                  <path d="M12 2v4M12 18v4M2 12h4M18 12h4" />
                </svg>
                Point
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function useReportedHeight(stage: Stage): RefObject<HTMLDivElement | null> {
  const stack = useRef<HTMLDivElement>(null);
  const [drawn] = useState(() => new WeakSet<Element>());
  useLayoutEffect(() => {
    const element = stack.current;
    if (!element || stage.kind !== "up") return;
    const report = () => {
      const tall = element.getBoundingClientRect().height;
      let yet = 0;
      for (const sheet of element.querySelectorAll<HTMLElement>(".sheet[data-writing]")) {
        const cap = parseFloat(getComputedStyle(sheet).maxHeight);
        if (Number.isFinite(cap)) yet += Math.max(0, cap - sheet.offsetHeight);
      }
      const height = tall + yet + ROOM_PX;
      const held = tall + ROOM_PX <= window.innerHeight;
      for (const sheet of element.querySelectorAll<HTMLElement>(".sheet")) {
        if (drawn.has(sheet)) continue;
        if (held) drawn.add(sheet);
        (sheet.closest<HTMLElement>(".sheet-wrap") ?? sheet).style.visibility = held
          ? ""
          : "hidden";
      }
      const solid = [...element.querySelectorAll(".sheet, .capsule")].map((box) => {
        const { x, y, width, height: tall } = box.getBoundingClientRect();
        return {
          x: Math.round(x),
          y: Math.round(y),
          width: Math.round(width),
          height: Math.round(tall),
        };
      });
      window.atlas.capsule.act({ kind: "height", height: Math.ceil(height), solid });
    };
    report();
    const resized = new ResizeObserver(report);
    resized.observe(element);
    const changed = new MutationObserver(report);
    changed.observe(element, {
      childList: true,
      subtree: true,
      characterData: true,
      attributeFilter: ["data-writing"],
    });
    // ResizeObserver doesn't hear a transform: measured again once the entrance ends.
    element.addEventListener("animationend", report);
    window.addEventListener("resize", report);
    return () => {
      resized.disconnect();
      changed.disconnect();
      element.removeEventListener("animationend", report);
      window.removeEventListener("resize", report);
    };
  }, [stage, drawn]);
  return stack;
}

/** macOS activates Atlas at a mouse-up on it, so main hears each press to give the front back. */
function useGlass(up: boolean): void {
  useEffect(() => {
    if (!up) return;
    let over = true;
    let at: { x: number; y: number } | null = null;
    let down = false;
    const solid = (target: EventTarget | null) =>
      target instanceof Element && target.closest(".sheet, .capsule") !== null;
    const tell = (target: EventTarget | null) => {
      const now = !solid(target);
      if (now === over) return;
      over = now;
      window.atlas.capsule.act({ kind: "glass", over: now });
    };
    const onDown = (event: PointerEvent) => {
      if (!solid(event.target)) return;
      down = true;
      window.atlas.capsule.act({ kind: "pointer-down" });
    };
    const onUp = () => {
      if (!down) return;
      down = false;
      window.atlas.capsule.act({ kind: "pointer-up" });
    };
    const onMove = (event: PointerEvent) => {
      at = { x: event.clientX, y: event.clientY };
      tell(event.target);
    };
    const changed = new MutationObserver(() => {
      if (at) tell(document.elementFromPoint(at.x, at.y));
    });
    changed.observe(document.body, { childList: true, subtree: true });
    const onLeave = () => tell(null);
    window.addEventListener("pointermove", onMove);
    document.documentElement.addEventListener("pointerleave", onLeave);
    window.addEventListener("pointerdown", onDown, true);
    window.addEventListener("pointerup", onUp, true);
    window.addEventListener("pointercancel", onUp, true);
    return () => {
      window.removeEventListener("pointermove", onMove);
      document.documentElement.removeEventListener("pointerleave", onLeave);
      window.removeEventListener("pointerdown", onDown, true);
      window.removeEventListener("pointerup", onUp, true);
      window.removeEventListener("pointercancel", onUp, true);
      changed.disconnect();
    };
  }, [up]);
}
