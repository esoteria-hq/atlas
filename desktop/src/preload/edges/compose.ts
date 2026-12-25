// window.atlas.compose: a Compose press over the main window, which works the page. Main answers
// and tells it in main/compose/.
import type { HeardOutcome, Hearing, WindowOutcome, WindowReply, WordsHeard } from "../capsule";
import { custom, edge, event, send, type Pipe } from "../edge";

declare module "../bridge" {
  interface AtlasBridge {
    /** Compose over the main window (docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md);
     * main hears the main window's alone. */
    compose: {
      /** Says whether the screen showing takes the Compose key: a takeover doesn't, so a press over
       * it runs as over any other app. Main keeps the last said. */
      takesKey(takes: boolean): void;
      /** The words of each press over this window: the listener acts on them and resolves with what
       * they did, which the capsule says (`unhandled`: main runs them as an ordinary press). Main
       * waits for that answer once the words arrive; words arriving too late for it are never heard
       * here. Returns the unsubscribe. */
      onHeard(listener: (hearing: Hearing) => Promise<HeardOutcome>): () => void;
      /**
       * The Compose key is down over this window (true) and let go (false), for its lit card's
       * light
       * to answer the key. Absent at the website. */
      onPressing?(listener: (down: boolean) => void): () => void;
      /**
       * The capsule holds the Compose words (true) or no longer does (false): the window prints no
       * say
       * line meanwhile, since a word said then goes to the capsule. Absent at the website. */
      onCapsuleHolds?(listener: (on: boolean) => void): () => void;
    };
  }
}

const heard = event<(words: WordsHeard) => void>("compose:heard");
const drop = event<(id: string | { forget: string }) => void>("compose:drop");
const taken = send<(id: string) => void>("compose:taken", 1);
const outcome = send<(id: string, outcome: WindowOutcome) => void>("compose:outcome", 2);

function hearWords(pipe: Pipe, listener: (hearing: Hearing) => Promise<HeardOutcome>): () => void {
  const hearing = new Map<string, (stop: boolean) => void>();
  const stopHeard = pipe.on(heard, ({ id, words, takeBy }) => {
    if (Date.now() > takeBy) return;
    let reply: Promise<WindowReply> | undefined;
    let release: ((stop: boolean) => void) | undefined;
    const dropped = () => !hearing.has(id);
    const follow: NonNullable<Hearing["follow"]> = (answer, dispose) => {
      reply = answer.catch(() => ({ kind: "failed" }));
      release = dispose;
    };
    hearing.set(id, (stop) => {
      hearing.delete(id);
      release?.(stop);
    });
    pipe.send(taken, id);
    void Promise.resolve()
      .then(() => listener({ words, dropped, follow }))
      // Once a listener throws, it may already have dispatched the request.
      .catch((): HeardOutcome => ({ kind: "refused", notice: "Check Atlas before trying again." }))
      .then(async (done) => {
        if (dropped()) return;
        if ((done.kind === "sent" || done.kind === "acted") && reply) {
          pipe.send(outcome, id, { kind: "following", sent: done });
          const result = await reply;
          if (dropped()) return;
          pipe.send(outcome, id, { kind: "reply", reply: result });
        } else {
          release?.(false);
          pipe.send(outcome, id, done);
        }
        hearing.delete(id);
      });
  });
  const stopDrop = pipe.on(drop, (value) => {
    if (typeof value === "string") hearing.get(value)?.(true);
    else hearing.get(value.forget)?.(false);
  });
  return () => {
    for (const release of hearing.values()) release(false);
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
