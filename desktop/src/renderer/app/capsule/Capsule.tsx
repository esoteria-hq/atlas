// The capsule (old Atlas AssistPill.tsx, ADR-345, ADR-1790): the thin ink capsule for every press,
// the orb and the wave with no words (a notice keeps its one line, a recording's check-in its
// question and keys), the sheet above it, the open as a press shows it and the exit as it ends.
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { guardKeys } from "../../components/fresh-press-guard";
import "./capsule-tokens.css";
import "./capsule.css";
import "./sheet.css";
import "./exit.css";
import "./capsule-v5.css";
import "./meeting.css";
import { Sheet } from "./ComposeViews";
import { CuePlayer } from "./cue-player";
import { MeetingCheckIn } from "./MeetingViews";
import { Microphone } from "./microphone";
import { CapsuleOrb, type CapsuleOrbState } from "./orb/CapsuleOrb";
import { CapsuleLine, HeardLine } from "./CapsuleLine";
import { SheetMark } from "./sheet-parts";
import { isBead, type Shown, type Stage, useStage } from "./stage";
import { nextFrame } from "../../lib/timers";
import { noticeWords } from "../../../shared/notice-words";
import { OUT_OF_REACH } from "../../../shared/reach";
import { barHeights, useWaveLevel } from "./wave";

/** The window's room around what it shows, for the light over it and the shadow under it (old
 * Atlas ADR-1523; P32): `#root`'s padding in capsule.css. */
const ROOM_PX = 40 + 38;
/** The room under the stack, for the capsule's shadow. */
const FOOT_ROOM_PX = 38;

/** The orb is what says what Atlas is doing (old Atlas ORB_FOR_PHASE, ORB-SPEC's states): it
 * listens while the mic is open, thinks while the words are read and the window captured, works
 * while the run goes, and is idle once Atlas is done: an answer or questions standing, a notice, a
 * card waiting for the user (ORB-SPEC's `held` is work paused, offline or signed out, never a card
 * waiting). */
export function orbStateFor(view: Shown): CapsuleOrbState {
  switch (view.kind) {
    // An offer, not work: the orb rests (P28).
    case "meeting-offer":
      return "idle";
    case "meeting-check-in":
      return "listening";
    case "listening":
      return "listening";
    case "working":
      return view.going ? "working" : "thinking";
    case "answer":
    case "questions":
    case "review":
    case "notice":
    case "done":
      return "idle";
  }
}

/** What the orb says for `view`, read by a screen reader (it is an image). */
export function orbSaysFor(view: Shown): string | undefined {
  if (view.kind === "answer" && view.card?.waiting) return "Atlas is waiting for you";
  return undefined;
}

/** The gesture, beside the wave on the first presses ever (P11). */
const TEACH = { hold: "Speak, then let go", tap: "Speak, then tap again" } as const;

/** A notice that names the key (P11): how it's pressed, its keycaps, then the rest. */
function NamedKey({
  how = "Hold",
  caps,
  then,
}: {
  how?: "Hold" | "Tap";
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

/** What the capsule's one live region says for `view` (P14): each state once, never what Atlas
 * heard (a press's own words are not read back to it). */
export function spokenFor(view: Shown): string {
  switch (view.kind) {
    case "listening":
      return view.under ? "" : "Listening";
    case "working":
      return view.line ? view.line.replace(/…$/, "") : "";
    case "done":
      return view.words ?? "Done";
    case "notice":
      return noticeWords(view);
    case "answer": {
      const card = view.card;
      if (card?.waiting && card.unreached) return `${card.summary}. ${OUT_OF_REACH}`;
      // Not this press's card: not lit, and its yes needs a click (P-R197).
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
    case "review":
      return "Send it?";
    case "meeting-offer":
      return `${view.title}. Record audio?`;
    case "meeting-check-in":
      return "Still in the meeting?";
  }
}

/** A card waits for the user in the sheet: the light is the sheet's then, never the bar's. */
const cardWaiting = (view: Shown): boolean => view.kind === "answer" && Boolean(view.card?.waiting);

const closingOf = (stage: Stage): string | undefined =>
  stage.kind === "closing"
    ? stage.fast
      ? "fast"
      : stage.withSheet
        ? "with-sheet"
        : "alone"
    : undefined;

export function Capsule() {
  // A key that acts takes only a fresh press in the pill too.
  useEffect(() => guardKeys(window), []);
  const { stage, opening, unfurling, hear } = useStage();
  const { level, hear: hearLevel, rest } = useWaveLevel();
  // The mic is down from each press's open until it says it is live (old Atlas's late mic).
  const [micLive, setMicLive] = useState(false);
  // Live objects, made once for the capsule's life: React's compiler caches values only to save
  // work, and a new microphone mid-take would lose the one recording.
  const [microphone] = useState(
    () => new Microphone({ onLevel: hearLevel, onLive: () => setMicLive(true) }),
  );
  const [cues] = useState(() => new CuePlayer());
  const stack = useReportedHeight(stage);
  const view = stage.view;
  const up = stage.kind === "up";
  useGlass(up);

  useEffect(() => {
    document.documentElement.classList.add("capsule-shell");
    const offView = window.atlas.capsule.onView((next) => {
      hear(next);
      if (next.kind !== "listening") rest();
    });
    const offMic = window.atlas.capsule.onMic((command) => {
      setMicLive(false);
      if (command.kind === "open") void microphone.open(command.takeId);
      else microphone.stop(command.kind, command.takeId);
    });
    const offCue = window.atlas.capsule.onCue((kind) => cues.play(kind));
    // The user's Sounds switch, told at start and on each change (P14).
    const offSounds = window.atlas.capsule.onSounds?.((on) => {
      cues.on = on;
    });
    window.atlas.capsule.act({ kind: "ready" });
    return () => {
      offView();
      offMic();
      offCue();
      offSounds?.();
      // A take still draining goes with the capsule; its timer would fire on a window gone.
      microphone.stop("drop");
    };
  }, [microphone, cues, hear, rest]);

  const listening = up && view.kind === "listening";
  // One voice for the whole capsule (P14), written once per state, empty while parked.
  const spoken = up ? spokenFor(view) : "";
  const bead = isBead(view);
  // A verify run's key-to-paint timing: the frame after the key's bead arrived (not the bead
  // under a sheet).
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
          (view.kind === "working" && !view.line && !view.heard) ||
          (view.kind === "done" && !view.words) ||
          view.kind === "review" ||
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
          />
          {view.kind === "done" && (
            <span className="capsule-check" aria-hidden="true">
              <SheetMark name="done" />
            </span>
          )}
        </span>
        {view.kind === "meeting-check-in" ? (
          <MeetingCheckIn view={view} />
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
          view.line ? (
            <CapsuleLine
              key={String(view.going)}
              words={view.line}
              going={view.going}
              escNow={view.escNow === true}
            />
          ) : (
            view.heard && <HeardLine words={view.heard} />
          )
        ) : view.kind === "review" || bead ? null : (
          <>
            <span className="capsule-lane" aria-hidden="true" data-opening={unfurling || undefined}>
              <span className="capsule-wave">
                {barHeights(listening && micLive ? level : 0).map((height, i) => (
                  <span key={i} className="capsule-bar" style={{ height: `${height}px` }} />
                ))}
              </span>
            </span>
            {view.kind === "listening" && view.teach && (
              <span className="capsule-line" data-teach="">
                {TEACH[view.teach]}
              </span>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/** Tells main how tall the window must be for what shows: the stack, and the room around it. The
 * stack is laid out from the window's foot at its content's own height, never held to the
 * window's (a sheet's own cap is what makes its body scroll), so one report is right however tall
 * the window is now. While an answer is being written the report holds the room its sheet may
 * still grow into, up to that cap, so each line it gets lands in a window already tall enough; the
 * room is empty glass. A sheet new to the stack is drawn only once the window holds it, so it
 * comes up at its full size in one step; once drawn it stays drawn as it grows. A change to what
 * the stack holds reports again, as does the window's resize. */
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
      // The stack's top is inside the window: every sheet in it is whole.
      const held = tall + FOOT_ROOM_PX <= window.innerHeight;
      for (const sheet of element.querySelectorAll<HTMLElement>(".sheet")) {
        if (drawn.has(sheet)) continue;
        if (held) drawn.add(sheet);
        (sheet.closest<HTMLElement>(".sheet-wrap") ?? sheet).style.visibility = held
          ? ""
          : "hidden";
      }
      // What a click outside is measured against: the sheet and the bar, never the glass (P-R206).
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
    // The sheet rises in with a transform, which no ResizeObserver hears: its box is measured
    // again once the entrance ends, so a click on its first line is not "outside" (VERIFY-PILL-2).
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

/** The window's empty glass is not there (P-R206): main passes the mouse through it to the app
 * behind and forwards only its moves, so the page says when the pointer crosses onto the sheet or
 * the bar (false) and back onto the glass (true), and main takes the mouse only over those. A
 * press on the glass is never the page's to hear. Hit-testing only: nothing lights and nothing is
 * armed by it.
 *
 * A mouse button down on the sheet or the bar, and up again wherever it comes up, is told to main
 * too: macOS makes Atlas the active app at that mouse-up, and main gives the front back to the app
 * the user was in (main/capsule-front.ts). Heard before any key's own handler can stop it. */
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
    // What it draws changed under a still pointer: asked again where the pointer is.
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
