// The capsule in the browser preview (`?scene=capsule`, `?scene=capsule-click-only`): the real
// capsule renderer showing a Compose press's answer with the card it drafted, one of the world's
// waiting cards, and main's part played here: a click decides it with the outcome said a moment
// later, Open in Approvals and ✕ start it over. `?scene=capsule-working`: a press at work, its
// steps coming in one at a time, over again. `?scene=capsule-meeting-call`, `-soon` and
// `-check-in`: a meeting's question, asked again once answered or once its minute runs out.
import type { ApprovalCard } from "../src/contract/generated";
import type { AtlasBridge, CapsuleAction, CapsuleView } from "../src/preload/bridge";
import { setAsideWords } from "../src/shared/card-outcome";
import type { FakeEngine } from "../tests/renderer/fake-engine";
import { nextMorning } from "../tests/renderer/fake-card-attention";
import { FakeKeys } from "../tests/renderer/fake-keys";

/** What main would show after a press that drafted `card` and two more. */
function answerFor(card: ApprovalCard, outcome: string | null, waiting: boolean): CapsuleView {
  return {
    kind: "answer",
    text: "",
    insertable: false,
    line: "Drafted 3. The other 2 wait in Needs you.",
    card: {
      id: card.id,
      summary: card.summary,
      clickOnly: card.click_only,
      yes: card.yes_word,
      outcome,
      waiting,
      asked: true,
    },
  };
}

/** What the capsule window reaches of window.atlas. */
type CapsuleWindowBridge = Pick<AtlasBridge, "capsule" | "links" | "keys">;

/** window.atlas for the capsule window, with the first waiting card of the kind `clickOnly` asks. */
export function capsuleBridge(engine: FakeEngine, clickOnly: boolean): CapsuleWindowBridge {
  const card = [...engine.cards.values()].find(
    (each) => each.status === "pending" && each.click_only === clickOnly,
  );
  if (!card) throw new Error("the preview's world has no such card waiting");
  let show: (view: CapsuleView) => void = () => undefined;
  const start = () => show(answerFor(card, null, true));
  const decided = (decision: "approve" | "not_now" | "dismiss") => {
    if (decision === "not_now") {
      show(answerFor(card, setAsideWords(nextMorning()), false));
      return void setTimeout(start, 4_000);
    }
    // As main does: once it goes the card leaves, and the capsule with it.
    show({ kind: "hidden", closing: true });
    setTimeout(start, 1_500);
  };
  const act = (action: CapsuleAction) => {
    if (action.kind === "decide") {
      // As main does: the decision goes at once.
      decided(action.decision);
    } else if (action.kind === "open-approvals" || action.kind === "close") {
      console.info("[preview] main would", action.kind, "and park the capsule");
      show({ kind: "hidden", closing: true });
      setTimeout(start, 1_500);
    }
  };
  return {
    capsule: {
      onView: (listener) => {
        show = listener;
        setTimeout(start, 300);
        return () => undefined;
      },
      onMic: () => () => undefined,
      sendMic: () => undefined,
      onCue: () => () => undefined,
      act,
    },
    links: {
      open: (url: string) => window.open(url, "_blank", "noopener"),
      openDriveFile: () => undefined,
    },
    keys: new FakeKeys().bridge,
  };
}

/** The Status line as a press goes on: the light alone for plain work, else its kind of work. */
const LINES = [null, "Digging around…", "Doing some reading…", null, "Working on my computer…"];

/** window.atlas for the capsule window at work: a new Status line every second and a half, round
 * and round. */
export function workingBridge(): CapsuleWindowBridge {
  return {
    capsule: {
      onView: (listener) => {
        let shown = 0;
        const tick = () => {
          listener({ kind: "working", going: true, line: LINES[shown] ?? null });
          shown = (shown + 1) % LINES.length;
        };
        tick();
        const timer = setInterval(tick, 1_500);
        return () => clearInterval(timer);
      },
      onMic: () => () => undefined,
      sendMic: () => undefined,
      onCue: () => () => undefined,
      act: () => undefined,
    },
    links: {
      open: (url: string) => window.open(url, "_blank", "noopener"),
      openDriveFile: () => undefined,
    },
    keys: new FakeKeys().bridge,
  };
}

/** The meeting question `which` asks ("call", "soon", "check-in"), its minute starting now. */
function meetingView(which: string): CapsuleView {
  const now = Date.now();
  if (which === "check-in")
    return {
      kind: "meeting-check-in",
      title: "Acme renewal: pricing",
      startedAt: now - 2 * 60 * 60_000 - 14_000,
      stopsAt: now + 60_000,
      waitMs: 60_000,
    };
  if (which === "call")
    return {
      kind: "meeting-offer",
      title: "Zoom meeting",
      scheduled: false,
      closesAt: now + 60_000,
      waitMs: 60_000,
      meeting: null,
    };
  const start = new Date(now + 2 * 60_000);
  start.setSeconds(0, 0);
  return {
    kind: "meeting-offer",
    title: "Acme renewal: pricing",
    scheduled: true,
    closesAt: now + 60_000,
    waitMs: 60_000,
    meeting: {
      start: start.toISOString(),
      end: new Date(start.getTime() + 30 * 60_000).toISOString(),
      app: "Google Meet",
      people: ["Priya Shah", "Marcus Lee", "Elena Ruiz", "Tom Becker"],
      briefReady: true,
    },
  };
}

/** window.atlas for a meeting's question: main's part played here, each answer (or the minute
 * running out) closing the capsule and asking again a moment later. */
export function meetingBridge(which: string): CapsuleWindowBridge {
  let show: (view: CapsuleView) => void = () => undefined;
  let lapse: ReturnType<typeof setTimeout> | undefined;
  const ask = () => {
    const view = meetingView(which);
    show(view);
    clearTimeout(lapse);
    lapse = setTimeout(close, view.kind === "meeting-offer" ? view.waitMs : 60_000);
  };
  const close = () => {
    clearTimeout(lapse);
    show({ kind: "hidden", closing: true });
    setTimeout(ask, 1_500);
  };
  const act = (action: CapsuleAction) => {
    if (action.kind === "meeting-brief") return console.info("[preview] main would open the brief");
    if (action.kind !== "height" && action.kind !== "ready") close();
  };
  return {
    capsule: {
      onView: (listener) => {
        show = listener;
        setTimeout(ask, 300);
        return () => undefined;
      },
      onMic: () => () => undefined,
      sendMic: () => undefined,
      onCue: () => () => undefined,
      act,
    },
    links: {
      open: (url: string) => window.open(url, "_blank", "noopener"),
      openDriveFile: () => undefined,
    },
    keys: new FakeKeys().bridge,
  };
}
