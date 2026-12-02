// The capsule rendered alone with a fake window.atlas, and the views its tests show it.
import { FakeKeys } from "./fake-keys";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type {
  AtlasBridge,
  CapsuleAction,
  CapsuleCard,
  CapsuleView,
  MicCommand,
} from "../../src/preload/bridge";
import { Capsule } from "../../src/renderer/app/capsule/Capsule";

export function openCapsule() {
  let show: (view: CapsuleView) => void = () => undefined;
  let hearMic: (command: MicCommand) => void = () => undefined;
  const actions: CapsuleAction[] = [];
  const opened: string[] = [];
  window.atlas = {
    capsule: {
      onView: (listener) => {
        show = listener;
        return () => undefined;
      },
      onMic: (listener) => {
        hearMic = listener;
        return () => undefined;
      },
      sendMic: () => undefined,
      onCue: () => () => undefined,
      act: (action) => actions.push(action),
    },
    links: { open: (url) => opened.push(url), openDriveFile: () => undefined },
    keys: new FakeKeys().bridge,
  } as Partial<AtlasBridge> as AtlasBridge;
  render(<Capsule />);
  const view = (next: CapsuleView) => act(() => show(next));
  /** Main drives the mic, and the capsule waits for what the mic does in answer. */
  const mic = (command: MicCommand) =>
    act(async () => {
      hearMic(command);
      await new Promise((resolve) => setTimeout(resolve, 0));
    });
  /** What the user pressed, without the capsule's height reports, its ready, its paint marks, its
   * reading reports and its mouse buttons going down and up. */
  const pressed = () =>
    actions.filter(
      (action) =>
        !["height", "ready", "painted", "reading", "glass", "pointer-down", "pointer-up"].includes(
          action.kind,
        ),
    );
  return { view, mic, pressed, sent: () => actions, opened, user: userEvent.setup() };
}

export const answer = (text: string): CapsuleView => ({
  kind: "answer",
  text,
  insertable: true,
  line: null,
});
/** An answer carrying the card its press drafted, waiting for the user unless `card` says. */
export const drafted = (card: Partial<CapsuleCard> = {}): CapsuleView => ({
  kind: "answer",
  text: "",
  insertable: false,
  line: "Drafted. It's waiting for you in Needs you.",
  card: {
    id: "card-1",
    summary: "Invite priya@acme.com: Thursday 3pm",
    clickOnly: false,
    yes: "Book",
    outcome: null,
    waiting: true,
    asked: true,
    ...card,
  },
});
export const article = () => screen.getByRole("article", { name: "Atlas's answer" });
/** How the line that runs out with a meeting question's minute is timed: its whole minute, and
 * how far into it the view came. */
export const timeLeft = () => {
  const line = document.querySelector<HTMLElement>("[data-time-left]");
  return line && { duration: line.style.animationDuration, delay: line.style.animationDelay };
};
