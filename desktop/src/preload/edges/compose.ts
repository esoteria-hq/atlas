// window.atlas.compose: a Compose press over the main window, which works the page. Main answers
// and tells it in main/compose/ (`startCompose`, atlas-window.ts).
import type { HeardOutcome, Hearing, WordsHeard } from "../capsule";
import { custom, edge, event, send, type Pipe } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Compose over the main window, which works the page
     * (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md); main hears the main window's
     * alone. */
    compose: {
      /** Says whether the screen showing takes the Compose key: a takeover doesn't, so a press over
       * it runs as over any other app. Main keeps the last said. */
      takesKey(takes: boolean): void;
      /** The words of each press over this window: the listener acts on them and resolves with what
       * they did, which the capsule says (`unhandled`: main runs them as an ordinary press). Main
       * waits for that answer once the words arrive; words arriving too late for it are never heard
       * here. Returns the unsubscribe. */
      onHeard(listener: (hearing: Hearing) => Promise<HeardOutcome>): () => void;
      /** The Compose key is down over this window (true) and let go (false), for its lit card's
       * light to answer the key (FIX-SPEC-PILL P12). Absent at the website. */
      onPressing?(listener: (down: boolean) => void): () => void;
      /** The capsule holds the Compose words (questions stand there) (true) or no longer does
       * (false): the window prints no say line meanwhile, since a word said then goes to the capsule
       * (FIX-SPEC-PILL-2 P-R199 c). Absent at the website. */
      onCapsuleHolds?(listener: (on: boolean) => void): () => void;
    };
  }
}

const heard = event<(words: WordsHeard) => void>("compose:heard");
const drop = event<(id: string) => void>("compose:drop");
const taken = send<(id: string) => void>("compose:taken", 1);
const outcome = send<(id: string, outcome: HeardOutcome) => void>("compose:outcome", 2);

/** Words main hands this window (main/compose/atlas-window.ts): taken at once, so main waits for
 * what they did rather than running them itself, unless they came too late for that; dropped when
 * main says the press stopped. A listener that fails leaves them to an ordinary press. */
function hearWords(pipe: Pipe, listener: (hearing: Hearing) => Promise<HeardOutcome>): () => void {
  // Each set of words being worked out, and whether main has dropped them since.
  const hearing = new Map<string, boolean>();
  const stopHeard = pipe.on(heard, ({ id, words, takeBy, confirmed }) => {
    if (Date.now() > takeBy) return;
    hearing.set(id, false);
    pipe.send(taken, id);
    void Promise.resolve()
      .then(() =>
        listener({ words, dropped: () => hearing.get(id) === true, confirmed: confirmed === true }),
      )
      .catch((): HeardOutcome => ({ kind: "unhandled" }))
      .then((done) => {
        hearing.delete(id);
        pipe.send(outcome, id, done);
      });
  });
  const stopDrop = pipe.on(drop, (id) => {
    if (hearing.has(id)) hearing.set(id, true);
  });
  return () => {
    stopHeard();
    stopDrop();
  };
}

export const composeEdge = edge(
  "compose",
  {
    takesKey: send("compose:takes-key", 1),
    onHeard: custom(
      (pipe) => (listener: (hearing: Hearing) => Promise<HeardOutcome>) =>
        hearWords(pipe, listener),
    ),
    onPressing: event("compose:pressing"),
    onCapsuleHolds: event("compose:capsule-holds"),
  },
  { heard, drop, taken, outcome },
);
